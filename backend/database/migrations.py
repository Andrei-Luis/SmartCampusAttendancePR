import argparse
import sqlite3
from pathlib import Path

from backend.config import databasePath


def migrate_database(path=databasePath):

    database = Path(path)
    if not database.is_file():
        raise FileNotFoundError(f"Database does not exist: {database}")

    connection = sqlite3.connect(database, timeout=30, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("BEGIN IMMEDIATE")

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        required = {"students", "sections", "face_encodings"}
        missing = required - tables
        if missing:
            raise RuntimeError(
                "Database is missing expected existing table(s): "
                + ", ".join(sorted(missing))
            )

        student_columns = {
            row[1] for row in connection.execute('PRAGMA table_info("students")')
        }
        additions = (
            ("parentGuardianName", "VARCHAR(150)"),
            ("parentGuardianPhone", "VARCHAR(40)"),
        )
        for column_name, column_type in additions:
            if column_name not in student_columns:
                connection.execute(
                    f'ALTER TABLE "students" ADD COLUMN "{column_name}" {column_type}'
                )

        connection.execute(
            '''CREATE TABLE IF NOT EXISTS "attendance_records" (
                "attendanceId" INTEGER NOT NULL PRIMARY KEY,
                "studentId" INTEGER NOT NULL,
                "recognitionDate" VARCHAR(10) NOT NULL,
                "recognizedAt" VARCHAR(40) NOT NULL,
                "recognitionNumber" INTEGER NOT NULL
                    CHECK ("recognitionNumber" IN (1, 2)),
                "smsStatus" VARCHAR(32) NOT NULL DEFAULT 'pending',
                "smsIdempotencyKey" VARCHAR(64),
                "smsAttemptedAt" VARCHAR(40),
                "smsBatchId" VARCHAR(100),
                "smsErrorCode" VARCHAR(48),
                CONSTRAINT "uq_attendance_student_date_number"
                    UNIQUE ("studentId", "recognitionDate", "recognitionNumber"),
                FOREIGN KEY ("studentId") REFERENCES "students" ("studentId")
            )'''
        )

        attendance_columns = {
            row[1]
            for row in connection.execute('PRAGMA table_info("attendance_records")')
        }
        attendance_additions = (
            ("smsIdempotencyKey", "VARCHAR(64)"),
            ("smsAttemptedAt", "VARCHAR(40)"),
            ("smsBatchId", "VARCHAR(100)"),
            ("smsErrorCode", "VARCHAR(48)"),
        )
        for column_name, column_type in attendance_additions:
            if column_name not in attendance_columns:
                connection.execute(
                    f'ALTER TABLE "attendance_records" ADD COLUMN "{column_name}" {column_type}'
                )

        connection.execute("COMMIT")
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description="Apply safe SmartCampus SQLite migrations")
    parser.add_argument(
        "--database",
        type=Path,
        default=databasePath,
        help=f"SQLite database path (default: {databasePath})",
    )
    args = parser.parse_args()
    migrate_database(args.database)
    print(f"Database schema is up to date: {args.database}")


if __name__ == "__main__":
    main()
