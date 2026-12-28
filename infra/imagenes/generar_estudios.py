"""
Genera estudios DICOM sintéticos para probar el visor (#516).

Son figuras geométricas: ninguna imagen viene de una persona. Los datos del
paciente se pasan por parámetro y tienen que ser ficticios.

    docker run --rm -v "$PWD/infra/imagenes:/s" -v "$PWD/salida:/salida" python:3.12-slim \
      sh -c 'pip install -q pydicom==3.0.2 numpy==2.3.5 && python /s/generar_estudios.py /salida'
"""
import argparse
from datetime import datetime
from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

LADO = 256


def _corte(n, total):
    """Un «cráneo» de juguete: elipse externa, interior y una esfera que crece y se achica."""
    y, x = np.mgrid[0:LADO, 0:LADO]
    r = np.hypot((x - 128) / 1.0, (y - 128) / 1.2)
    escala = 0.6 + 0.4 * np.sin(np.pi * (n + 1) / (total + 1))
    imagen = np.full((LADO, LADO), -1000, np.int16)
    imagen[r < 100 * escala] = 900
    imagen[r < 92 * escala] = 40
    radio = max(0, 22 - abs(n - total // 2) * 4)
    imagen[np.hypot(x - 158, y - 112) < radio] = 75
    return imagen


def generar(destino, *, documento, apellido, nombre, nacimiento, descripcion, uid=None, cortes=12):
    destino.mkdir(parents=True, exist_ok=True)
    estudio, serie, marco = uid or generate_uid(), generate_uid(), generate_uid()
    ahora = datetime.now()
    for n in range(cortes):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = CTImageStorage
        meta.MediaStorageSOPInstanceUID = generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID, ds.SOPInstanceUID = CTImageStorage, meta.MediaStorageSOPInstanceUID
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = estudio, serie, marco
        ds.SpecificCharacterSet = "ISO_IR 192"
        ds.PatientID, ds.PatientName, ds.PatientBirthDate = documento, f"{apellido}^{nombre}", nacimiento
        ds.PatientSex = "O"
        ds.StudyDate = ds.SeriesDate = ds.ContentDate = ahora.strftime("%Y%m%d")
        ds.StudyTime = ds.SeriesTime = ds.ContentTime = ahora.strftime("%H%M%S")
        ds.StudyDescription, ds.SeriesDescription, ds.Modality = descripcion, "Axial sintética", "CT"
        ds.StudyID, ds.SeriesNumber, ds.InstanceNumber, ds.AccessionNumber = "1", 1, n + 1, ""
        ds.ImagePositionPatient, ds.ImageOrientationPatient = [-128, -128, n * 5], [1, 0, 0, 0, 1, 0]
        ds.PixelSpacing, ds.SliceThickness, ds.SliceLocation = [1, 1], 5, n * 5
        ds.Rows = ds.Columns = LADO
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 1
        ds.RescaleIntercept, ds.RescaleSlope, ds.WindowCenter, ds.WindowWidth = 0, 1, 40, 200
        ds.PixelData = _corte(n, cortes).tobytes()
        pydicom.dcmwrite(destino / f"{estudio}-{n:03}.dcm", ds, enforce_file_format=True)
    return estudio


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destino", type=Path)
    p.add_argument("--documento", default="30111222")
    p.add_argument("--apellido", default="Prueba")
    p.add_argument("--nombre", default="Ana")
    p.add_argument("--nacimiento", default="19800501")
    p.add_argument("--descripcion", default="TC de prueba (sintética)")
    a = p.parse_args()
    print(generar(a.destino, documento=a.documento, apellido=a.apellido, nombre=a.nombre,
                  nacimiento=a.nacimiento, descripcion=a.descripcion))
