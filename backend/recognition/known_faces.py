import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from backend.config import databasePath


FACE_ENCODING_LENGTH = 128

@dataclass(frozen=True)
class KnownFace:
    student_id: int
    student_name: str
    section_name: str
    encoding: np.ndarray = field(compare=False, repr=False)

def load_known_faces(database_path=databasePath):

    database = Path(database_path)
    if not database.is_file():
        return []

    try:
        with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
            rows = connection.execute(
                '''SELECT fe."encodingData", s."studentId", s."studentName", sec."sectionName"
                   FROM "face_encodings" AS fe
                   JOIN "students" AS s ON s."studentId" = fe."studentId"
                   JOIN "sections" AS sec ON sec."sectionId" = s."sectionId"
                   WHERE s."isActive" = 1
                   ORDER BY s."studentId", fe."encodingId"'''
            ).fetchall()
    except sqlite3.Error:
        return []

    known_faces = []
    for blob, student_id, student_name, section_name in rows:
        try:
            encoding = np.frombuffer(blob, dtype=np.float64)
        except (TypeError, ValueError):
            continue
        if encoding.shape != (FACE_ENCODING_LENGTH,) or not np.isfinite(encoding).all():
            continue
        if not student_name or not section_name:
            continue
        known_faces.append(
            KnownFace(
                student_id=int(student_id),
                student_name=str(student_name),
                section_name=str(section_name),
                encoding=encoding.copy(),
            )
        )
    return known_faces


loadKnownFaces = load_known_faces


knownFaces = load_known_faces()
