"""Padrón de proveedores de compras por financiador."""
from hashlib import sha256
from io import BytesIO
from time import monotonic

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import Workbook, load_workbook
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.simulacion.contexto import autor_real
from . import models as m
from .importaciones import _leer_archivo, _verificar_zip, limites_importacion
from .padron import validar_cbu, validar_cuit
from .permisos import plataforma, requerir_financiador

CAMPOS = ("razon_social", "cuit", "condicion_iva", "rubros", "contacto", "correo_ordenes", "modalidad", "plazo_dias", "ingresos_brutos")
# Columnas de la plantilla Excel (CAMPOS) más los datos que solo se cargan desde la ficha.
CAMPOS_API = (*CAMPOS, "contactos")
AREAS_CONTACTO = ("presupuesto", "facturacion", "tesoreria")
# Columnas opcionales de contacto por área: «Nombre; teléfono; correo».
CAMPOS_CONTACTO = tuple(f"contacto_{area}" for area in AREAS_CONTACTO)
CAMPOS_PLANTILLA = (*CAMPOS, *CAMPOS_CONTACTO)
MAX_CONTACTOS = 15
SALT = "financiadores.proveedores.v1"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class PuntoRetiroSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = m.PuntoRetiroProveedor
        fields = ("id", "nombre", "direccion", "activo")


class ContactoSerializer(serializers.Serializer):
    area = serializers.ChoiceField(choices=[("presupuesto", "Presupuesto"), ("facturacion", "Facturación"), ("tesoreria", "Tesorería")])
    nombre = serializers.CharField(max_length=160)
    telefono = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    correo = serializers.EmailField(max_length=254, required=False, allow_blank=True, default="")

    def to_internal_value(self, datos):
        if isinstance(datos, dict) and (extra := set(datos) - set(self.fields)):
            raise ValidationError({campo: "Campo no admitido." for campo in sorted(extra)})
        return super().to_internal_value(datos)

    def validate(self, datos):
        # Con partial=True (PATCH) DRF no aplica los default de los campos anidados.
        datos.setdefault("telefono", "")
        datos.setdefault("correo", "")
        if not datos["telefono"] and not datos["correo"]:
            raise ValidationError("Cada contacto necesita un teléfono o un correo.")
        return datos


class ProveedorSerializer(serializers.ModelSerializer):
    cuit = serializers.CharField(max_length=16)
    rubros = serializers.ListField(child=serializers.ChoiceField(choices=m.Proveedor.Rubro.choices), min_length=1, max_length=3)
    puntos_retiro = PuntoRetiroSerializer(many=True, required=False, max_length=100)
    ingresos_brutos = serializers.CharField(max_length=40, required=False, allow_blank=True)
    contactos = ContactoSerializer(many=True, required=False, max_length=MAX_CONTACTOS)

    class Meta:
        model = m.Proveedor
        fields = ("id", *CAMPOS_API, "activo", "puntos_retiro")

    def validate_cuit(self, valor):
        valor = valor.replace("-", "").replace(" ", "")
        try:
            validar_cuit(valor, "cuit")
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict["cuit"]) from exc
        if not valor:
            raise ValidationError("Ingresá el CUIT.")
        return valor

    def validate(self, datos):
        modalidad = datos.get("modalidad", getattr(self.instance, "modalidad", None))
        plazo = datos.get("plazo_dias", getattr(self.instance, "plazo_dias", None))
        if modalidad == m.Proveedor.Modalidad.CUENTA_CORRIENTE and not plazo:
            raise ValidationError({"plazo_dias": "Indicá el plazo de cuenta corriente en días."})
        if modalidad == m.Proveedor.Modalidad.ANTICIPADO:
            datos["plazo_dias"] = None
        if "rubros" in datos:
            datos["rubros"] = sorted(set(datos["rubros"]))
        for punto in datos.get("puntos_retiro", []):
            PuntoRetiroSerializer(data=punto).is_valid(raise_exception=True)
        puntos = [p["id"] for p in datos.get("puntos_retiro", []) if "id" in p]
        if len(set(puntos)) != len(puntos) or (puntos and (
            self.instance is None or self.instance.puntos_retiro.filter(pk__in=puntos).count() != len(puntos)
        )):
            raise ValidationError({"puntos_retiro": "Hay puntos repetidos o ajenos al proveedor."})
        return datos


class DatosBancariosSerializer(serializers.ModelSerializer):
    class Meta:
        model = m.DatosBancariosProveedor
        fields = ("banco", "titular", "cbu")

    def validate_cbu(self, valor):
        try:
            validar_cbu(valor)
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict["cbu"]) from exc
        return valor


class CambioProveedorSerializer(serializers.ModelSerializer):
    usuario = serializers.CharField(source="usuario.nombre")

    class Meta:
        model = m.CambioProveedor
        fields = ("id", "usuario", "creado", "anterior", "nuevo", "bancario")


def puede_tesoreria(usuario, financiador_id):
    return autor_real(usuario) == usuario and not plataforma(usuario) and m.MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True,
        activo=True, tesoreria_proveedores=True, rol__in=["admin", "operador"],
    ).exists()


def guardar_proveedor(*, financiador, usuario, datos, proveedor=None):
    puntos = datos.get("puntos_retiro", [])
    campos = {campo: valor for campo, valor in datos.items() if campo != "puntos_retiro"}
    anterior = dict(ProveedorSerializer(proveedor).data) if proveedor else {}
    qs = m.Proveedor.objects.filter(financiador=financiador, cuit=campos.get("cuit", getattr(proveedor, "cuit", "")))
    if qs.exclude(pk=getattr(proveedor, "pk", None)).exists():
        raise ValidationError({"cuit": "El CUIT ya está registrado en este financiador."})
    if proveedor is None:
        proveedor = m.Proveedor.objects.create(financiador=financiador, **campos)
    elif campos:
        for campo, valor in campos.items():
            setattr(proveedor, campo, valor)
        proveedor.save(update_fields=list(campos))
    for punto in puntos:
        pk = punto.get("id")
        valores = {campo: valor for campo, valor in punto.items() if campo != "id"}
        if pk:
            proveedor.puntos_retiro.filter(pk=pk).update(**valores)
        else:
            proveedor.puntos_retiro.create(**valores)
    registrar_cambio(proveedor, usuario, anterior, dict(ProveedorSerializer(proveedor).data))
    return proveedor


def registrar_cambio(proveedor, usuario, anterior, nuevo, *, bancario=False):
    if anterior != nuevo:
        m.CambioProveedor.objects.create(
            proveedor=proveedor, usuario=autor_real(usuario), anterior=anterior, nuevo=nuevo, bancario=bancario,
        )


def contactos_de_celdas(celdas):
    """Convierte las celdas «Nombre; teléfono; correo» en contactos; la validación la hace ProveedorSerializer."""
    contactos = []
    for area, celda in celdas:
        if celda.value is None or not str(celda.value).strip():
            continue
        partes = [p.strip() for p in str(celda.value).split(";")]
        if len(partes) > 3:
            return [], f"El contacto de {area} debe tener el formato «Nombre; teléfono; correo»."
        nombre, telefono, correo = [*partes, "", ""][:3]
        contactos.append({"area": area, "nombre": nombre, "telefono": telefono, "correo": correo})
    return contactos, None


def filas_proveedores(contenido, limite, inicio):
    _verificar_zip(contenido, limite, inicio)
    try:
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=False, keep_links=False)
    except Exception as exc:
        raise ValidationError("No se pudo leer la planilla .xlsx.") from exc
    try:
        if "Proveedores" not in libro:
            raise ValidationError("Falta la hoja Proveedores de la plantilla.")
        hoja = libro["Proveedores"]
        hoja.reset_dimensions()
        filas = hoja.iter_rows()
        encabezado = tuple(c.value for c in next(filas, ()))
        if encabezado not in (CAMPOS_PLANTILLA, CAMPOS, CAMPOS[:-1]):
            raise ValidationError("Los encabezados no coinciden con la plantilla de proveedores.")
        for numero, celdas in enumerate(filas, 2):
            if numero > limite["filas"] + 1 or monotonic() - inicio > limite["segundos"]:
                raise ValidationError("La planilla supera el límite de lectura. Dividila en archivos más chicos.")
            if all(c.value is None for c in celdas):
                continue
            if any(c.data_type == "f" for c in celdas) or any(c.value is not None for c in celdas[len(encabezado):]):
                yield numero, {}, "Usá solo las columnas de la plantilla y valores sin fórmulas."
                continue
            datos = {campo: c.value for campo, c in zip(CAMPOS, celdas) if c.value is not None}
            contactos, error = contactos_de_celdas(zip(AREAS_CONTACTO, celdas[len(CAMPOS):len(encabezado)]))
            if error:
                yield numero, {}, error
                continue
            if contactos:
                datos["contactos"] = contactos
            datos["rubros"] = [r.strip().lower() for r in str(datos.get("rubros", "")).split(",") if r.strip()]
            yield numero, datos, None
    finally:
        libro.close()


def clasificar_filas(org, filas):
    usados = set(m.Proveedor.objects.filter(financiador=org).values_list("cuit", flat=True))
    for numero, datos, error in filas:
        entrada = ProveedorSerializer(data=datos)
        if not error and not entrada.is_valid():
            error = entrada.errors
        if not error:
            cuit = entrada.validated_data["cuit"]
            if cuit in usados:
                error = {"cuit": ["CUIT duplicado en el padrón o en una fila anterior."]}
            else:
                usados.add(cuit)
        yield numero, entrada.validated_data if not error else datos, error


class ProveedoresMixin:
    @extend_schema(methods=["GET"], responses=ProveedorSerializer(many=True))
    @extend_schema(methods=["POST"], request=ProveedorSerializer, responses={201: ProveedorSerializer})
    @action(detail=True, methods=["get", "post"], url_path="proveedores")
    def proveedores(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=request.method == "POST")
        if request.method == "POST":
            entrada = ProveedorSerializer(data=request.data)
            entrada.is_valid(raise_exception=True)
            with transaction.atomic():
                m.Financiador.objects.select_for_update().get(pk=org.pk)
                proveedor = guardar_proveedor(financiador=org, usuario=request.user, datos=entrada.validated_data)
            return Response(ProveedorSerializer(proveedor).data, status=201)
        qs = m.Proveedor.objects.filter(financiador=org).prefetch_related("puntos_retiro")
        if request.query_params.get("activos") == "true":
            qs = qs.filter(activo=True)
        if texto := request.query_params.get("search", "").strip():
            qs = qs.filter(Q(razon_social__icontains=texto) | Q(cuit__icontains=texto.replace("-", "")))
        return self.lista(qs, ProveedorSerializer)

    @extend_schema(methods=["GET"], responses=ProveedorSerializer)
    @extend_schema(methods=["PATCH"], request=ProveedorSerializer, responses=ProveedorSerializer)
    @action(detail=True, methods=["get", "patch"], url_path=r"proveedores/(?P<proveedor_id>\d+)")
    def proveedor(self, request, pk=None, proveedor_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=request.method == "PATCH")
        qs = m.Proveedor.objects.filter(financiador=org)
        if request.method == "GET":
            proveedor = get_object_or_404(qs, pk=proveedor_id)
            return Response({**ProveedorSerializer(proveedor).data, "puede_tesoreria": puede_tesoreria(request.user, org.pk)})
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            proveedor = get_object_or_404(qs.select_for_update(), pk=proveedor_id)
            entrada = ProveedorSerializer(proveedor, data=request.data, partial=True)
            entrada.is_valid(raise_exception=True)
            proveedor = guardar_proveedor(financiador=org, usuario=request.user, datos=entrada.validated_data, proveedor=proveedor)
        return Response(ProveedorSerializer(proveedor).data)

    @extend_schema(responses=CambioProveedorSerializer(many=True))
    @action(detail=True, methods=["get"], url_path=r"proveedores/(?P<proveedor_id>\d+)/historial")
    def historial_proveedor(self, request, pk=None, proveedor_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        proveedor = get_object_or_404(m.Proveedor, financiador=org, pk=proveedor_id)
        cambios = proveedor.cambios.select_related("usuario")
        if not puede_tesoreria(request.user, org.pk):
            cambios = cambios.filter(bancario=False)
        pagina = self.paginate_queryset(cambios)
        return self.get_paginated_response(CambioProveedorSerializer(pagina, many=True).data)

    @extend_schema(methods=["GET"], responses=DatosBancariosSerializer)
    @extend_schema(methods=["PUT"], request=DatosBancariosSerializer, responses=DatosBancariosSerializer)
    @action(detail=True, methods=["get", "put"], url_path=r"proveedores/(?P<proveedor_id>\d+)/datos-bancarios")
    def datos_bancarios_proveedor(self, request, pk=None, proveedor_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=request.method == "PUT")
        if not puede_tesoreria(request.user, org.pk):
            raise PermissionDenied("Necesitás el permiso de Tesorería para acceder a datos bancarios.")
        qs = m.Proveedor.objects.filter(financiador=org)
        if request.method == "GET":
            proveedor = get_object_or_404(qs, pk=proveedor_id)
            banco = getattr(proveedor, "datos_bancarios", None)
            return Response(DatosBancariosSerializer(banco).data if banco else {})
        entrada = DatosBancariosSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with transaction.atomic():
            proveedor = get_object_or_404(qs.select_for_update(), pk=proveedor_id)
            banco = getattr(proveedor, "datos_bancarios", None)
            anterior = dict(DatosBancariosSerializer(banco).data) if banco else {}
            banco, _ = m.DatosBancariosProveedor.objects.update_or_create(proveedor=proveedor, defaults=entrada.validated_data)
            nuevo = dict(DatosBancariosSerializer(banco).data)
            registrar_cambio(proveedor, request.user, anterior, nuevo, bancario=True)
        return Response(nuevo)

    @extend_schema(responses={(200, MIME_XLSX): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="proveedores/plantilla")
    def plantilla_proveedores(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=True)
        libro = Workbook()
        hoja = libro.active
        hoja.title = "Proveedores"
        hoja.append(CAMPOS_PLANTILLA)
        guia = libro.create_sheet("Instrucciones")
        guia.append(["Rubros separados por coma: medicamentos, protesis, ortesis."])
        guia.append(["Modalidad: anticipado o cuenta_corriente. Indicá el plazo en días para cuenta corriente."])
        guia.append(["Ingresos brutos es opcional."])
        guia.append(["Contactos por área (opcional): «Nombre; teléfono; correo». Teléfono o correo es obligatorio."])
        guia.append(["El CUIT debe tener 11 dígitos. El archivo solo agrega proveedores nuevos."])
        archivo = BytesIO()
        libro.save(archivo)
        archivo.seek(0)
        return FileResponse(archivo, as_attachment=True, filename="plantilla-proveedores.xlsx", content_type=MIME_XLSX)

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "required": ["archivo"], "properties": {
            "archivo": {"type": "string", "format": "binary"}, "confirmacion": {"type": "string"},
        }}},
        responses=OpenApiTypes.OBJECT,
    )
    @action(detail=True, methods=["post"], url_path="proveedores/importacion")
    def importar_proveedores(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=True)
        archivo = request.FILES.get("archivo")
        if archivo is None:
            raise ValidationError({"archivo": "Adjuntá la planilla de proveedores."})
        inicio = monotonic()
        limite = limites_importacion()
        try:
            contenido = _leer_archivo(archivo, limite)
            filas = list(filas_proveedores(contenido, limite, inicio))
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        contexto = {"financiador": org.pk, "usuario": request.user.pk, "archivo": sha256(contenido).hexdigest()}
        token = request.data.get("confirmacion")
        if not token:
            return Response({
                "confirmacion": signing.dumps(contexto, salt=SALT),
                "filas": [
                    {"fila": n, "cuit": str(d.get("cuit", "")), "razon_social": str(d.get("razon_social", ""))[:200], "error": e}
                    for n, d, e in clasificar_filas(org, filas)
                ],
            })
        try:
            if signing.loads(token, salt=SALT, max_age=3600) != contexto:
                raise signing.BadSignature()
        except signing.BadSignature as exc:
            raise ValidationError("Volvé a generar la vista previa para este archivo.") from exc
        errores = []
        creados = 0
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            for numero, datos, error in clasificar_filas(org, filas):
                if error:
                    errores.append({"fila": numero, "error": error})
                else:
                    guardar_proveedor(financiador=org, usuario=request.user, datos=datos)
                    creados += 1
        return Response({"creados": creados, "errores": errores})
