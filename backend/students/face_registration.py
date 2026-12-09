import argparse
import sqlite3
from pathlib import Path

import face_recognition
import numpy as np

from backend.config import databasePath
from backend.database.migrations import migrate_database


FACE_ENCODING_LENGTH = 128
FACE_MATCH_TOLERANCE = 0.6


class FacePhotoError(ValueError):
    pass


def create_face_encoding(image_path):

    path = Path(image_path)
    if not path.is_file():
        raise FacePhotoError(f"Photo file does not exist: {path}")

    try:
        image = face_recognition.load_image_file(str(path))
        face_locations = face_recognition.face_locations(image, model="hog")
    except Exception as error:
        raise FacePhotoError(f"Could not read or process photo: {error}") from error

    if len(face_locations) == 0:
        raise FacePhotoError("Photo must contain exactly one detectable face; found none.")
    if len(face_locations) != 1:
        raise FacePhotoError(
            f"Photo must contain exactly one detectable face; found {len(face_locations)}."
        )

    try:
        encodings = face_recognition.face_encodings(
            image, known_face_locations=face_locations
        )
    except Exception as error:
        raise FacePhotoError(f"Could not generate a face encoding: {error}") from error

    if len(encodings) != 1:
        raise FacePhotoError("A face was detected, but its encoding could not be generated.")

    encoding = np.asarray(encodings[0], dtype=np.float64)
    if encoding.shape != (FACE_ENCODING_LENGTH,) or not np.isfinite(encoding).all():
        raise FacePhotoError("Generated face encoding is invalid.")
    return encoding


def _clean_text(value, label, maximum_length):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required.")
    cleaned = value.strip()
    if len(cleaned) > maximum_length:
        raise ValueError(f"{label} must be {maximum_length} characters or fewer.")
    return cleaned


def _has_duplicate_encoding(connection, encoding):
    for (stored_blob,) in connection.execute(
        'SELECT "encodingData" FROM "face_encodings"'
    ):
        try:
            stored = np.frombuffer(stored_blob, dtype=np.float64)
        except (TypeError, ValueError):
            continue
        if stored.shape != (FACE_ENCODING_LENGTH,) or not np.isfinite(stored).all():
            continue
        if np.linalg.norm(stored - encoding) < FACE_MATCH_TOLERANCE:
            return True
    return False


def register_student(
    student_id,
    student_name,
    section_name,
    parent_guardian_name,
    parent_guardian_phone,
    photo_path,
    is_active=True,
    database_path=databasePath,
):




    try:
        student_id = int(student_id)
    except (TypeError, ValueError) as error:
        raise ValueError("Student ID must be a positive integer.") from error
    if student_id <= 0:
        raise ValueError("Student ID must be a positive integer.")

    student_name = _clean_text(student_name, "Student name", 100)
    section_name = _clean_text(section_name, "Section", 100)
    parent_guardian_name = _clean_text(parent_guardian_name, "Parent/guardian name", 150)
    parent_guardian_phone = _clean_text(parent_guardian_phone, "Parent/guardian phone", 40)
    encoding = create_face_encoding(photo_path)
    database_path = Path(database_path)

    migrate_database(database_path)
    connection = sqlite3.connect(database_path, timeout=30, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("BEGIN IMMEDIATE")

        existing = connection.execute(
            'SELECT 1 FROM "students" WHERE "studentId" = ?', (student_id,)
        ).fetchone()
        if existing:
            raise ValueError(f"Student ID {student_id} is already registered; no data changed.")

        if _has_duplicate_encoding(connection, encoding):
            raise ValueError("This face is already registered in the database.")

        section = connection.execute(
            'SELECT "sectionId" FROM "sections" WHERE "sectionName" = ?',
            (section_name,),
        ).fetchone()
        if section:
            section_id = section[0]
        else:
            cursor = connection.execute(
                'INSERT INTO "sections" ("sectionName") VALUES (?)', (section_name,)
            )
            section_id = cursor.lastrowid

        connection.execute(
            '''INSERT INTO "students"
               ("studentId", "studentName", "sectionId", "isActive",
                "parentGuardianName", "parentGuardianPhone")
               VALUES (?, ?, ?, ?, ?, ?)''',
            (
                student_id,
                student_name,
                section_id,
                1 if is_active else 0,
                parent_guardian_name,
                parent_guardian_phone,
            ),
        )
        cursor = connection.execute(
            'INSERT INTO "face_encodings" ("studentId", "encodingData") VALUES (?, ?)',
            (student_id, sqlite3.Binary(encoding.tobytes(order="C"))),
        )
        encoding_id = cursor.lastrowid
        connection.execute("COMMIT")
        return {
            "student_id": student_id,
            "section_id": section_id,
            "encoding_id": encoding_id,
        }
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Register a student and create a face encoding from one photo"
    )
    parser.add_argument("--student-id", required=True, type=int)
    parser.add_argument("--student-name", required=True)
    parser.add_argument("--section", required=True)
    parser.add_argument("--parent-guardian-name", required=True)
    parser.add_argument("--parent-guardian-phone", required=True)
    parser.add_argument("--photo", required=True, type=Path)
    parser.add_argument("--inactive", action="store_true", help="register as inactive")
    parser.add_argument(
        "--database", type=Path, default=databasePath,
        help=f"SQLite database path (default: {databasePath})",
    )
    args = parser.parse_args()

    try:
        result = register_student(
            student_id=args.student_id,
            student_name=args.student_name,
            section_name=args.section,
            parent_guardian_name=args.parent_guardian_name,
            parent_guardian_phone=args.parent_guardian_phone,
            photo_path=args.photo,
            is_active=not args.inactive,
            database_path=args.database,
        )
    except (FacePhotoError, ValueError, sqlite3.Error, RuntimeError, OSError) as error:
        parser.exit(1, f"Registration failed: {error}\n")

    print(
        "Registration successful: "
        f"student_id={result['student_id']}, encoding_id={result['encoding_id']}"
    )


if __name__ == "__main__":
    main()
