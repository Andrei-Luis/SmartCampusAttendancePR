import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.config import databasePath


MANILA = ZoneInfo("Asia/Manila")
COOLDOWN = timedelta(hours=1)

ACCEPTED = "accepted"
COOLDOWN_ACTIVE = "cooldown_active"
DAILY_LIMIT_REACHED = "daily_limit_reached"
UNKNOWN_STUDENT = "unknown_student"
INACTIVE_STUDENT = "inactive_student"


@dataclass(frozen=True)
class AttendanceResult:
    accepted: bool
    status: str
    student_id: int
    attendance_id: int | None = None
    recognition_number: int | None = None
    recognition_date: str | None = None
    recognized_at: str | None = None
    cooldown_until: str | None = None


def _manila_now(now):
    if now is None:
        return datetime.now(MANILA)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(MANILA)


def _parse_saved_timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=MANILA)
    return parsed.astimezone(MANILA)


def _finish(connection, result):
    connection.execute("COMMIT")
    return result


def record_recognition(student_id, now=None, database_path=databasePath):

    try:
        student_id = int(student_id)
    except (TypeError, ValueError) as error:
        raise ValueError("student_id must be a positive integer") from error
    if student_id <= 0:
        raise ValueError("student_id must be a positive integer")

    local_now = _manila_now(now)
    recognition_date = local_now.date().isoformat()
    recognized_at = local_now.isoformat(timespec="microseconds")

    database = Path(database_path)
    if not database.is_file():
        raise FileNotFoundError(f"Database does not exist: {database}")

    connection = sqlite3.connect(database, timeout=30, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("BEGIN IMMEDIATE")

        student = connection.execute(
            'SELECT "isActive" FROM "students" WHERE "studentId" = ?',
            (student_id,),
        ).fetchone()
        if student is None:
            return _finish(
                connection,
                AttendanceResult(False, UNKNOWN_STUDENT, student_id),
            )
        if student[0] != 1:
            return _finish(
                connection,
                AttendanceResult(False, INACTIVE_STUDENT, student_id),
            )

        today_records = connection.execute(
            '''SELECT "recognitionNumber", "recognizedAt"
               FROM "attendance_records"
               WHERE "studentId" = ? AND "recognitionDate" = ?
               ORDER BY "recognitionNumber" DESC''',
            (student_id, recognition_date),
        ).fetchall()

        highest_number = today_records[0][0] if today_records else 0
        if highest_number >= 2:
            return _finish(
                connection,
                AttendanceResult(
                    False,
                    DAILY_LIMIT_REACHED,
                    student_id,
                    recognition_date=recognition_date,
                ),
            )

        if highest_number == 1:
            first_timestamp = _parse_saved_timestamp(today_records[0][1])
            cooldown_end = first_timestamp + COOLDOWN
            if local_now < cooldown_end:
                return _finish(
                    connection,
                    AttendanceResult(
                        False,
                        COOLDOWN_ACTIVE,
                        student_id,
                        recognition_date=recognition_date,
                        cooldown_until=cooldown_end.isoformat(timespec="microseconds"),
                    ),
                )
            recognition_number = 2
        else:
            recognition_number = 1

        cursor = connection.execute(
            '''INSERT INTO "attendance_records"
               ("studentId", "recognitionDate", "recognizedAt", "recognitionNumber")
               VALUES (?, ?, ?, ?)''',
            (student_id, recognition_date, recognized_at, recognition_number),
        )
        result = _finish(
            connection,
            AttendanceResult(
                True,
                ACCEPTED,
                student_id,
                attendance_id=cursor.lastrowid,
                recognition_number=recognition_number,
                recognition_date=recognition_date,
                recognized_at=recognized_at,
            ),
        )
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()

    if result.accepted:
        try:
            from backend.notifications.SmsNotif import enqueue_attendance_notification

            enqueue_attendance_notification(result.attendance_id, database)
        except Exception:
            pass
    return result


recordRecognition = record_recognition
