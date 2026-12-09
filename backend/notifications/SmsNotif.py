import queue
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.config import databasePath
from backend.notifications.sms_service import FAILED, QUEUED, UNKNOWN, send_textbee_sms


MANILA = ZoneInfo("Asia/Manila")
IDEMPOTENCY_WINDOW = timedelta(hours=24)


@dataclass(frozen=True)
class NotificationResult:
    status: str
    attendance_id: int
    error_code: str | None = None
    batch_id: str | None = None


def build_attendance_message(student_name, recognition_date, recognized_at, recognition_number=None):

    parsed = datetime.fromisoformat(recognized_at)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=MANILA)
    local = parsed.astimezone(MANILA)
    if local.date().isoformat() != recognition_date:
        raise ValueError("attendance_date_timestamp_mismatch")

    clean_name = " ".join(str(student_name).split())
    if not clean_name:
        raise ValueError("missing_student_name")
    attendance_type = {1: "Time In", 2: "Time Out"}.get(recognition_number)
    activity = {
        "Time In": "checked in",
        "Time Out": "checked out",
    }.get(attendance_type, "been recognized")
    return (
        "SMART CAMPUS ATTENDANCE\n\n"
        f"Your child, {clean_name}, has {activity} at school.\n\n"
        f"Attendance: {attendance_type or 'Recognition'}\n"
        f"Date: {recognition_date}\n"
        f"Time: {local.strftime('%H:%M:%S.%f')} (Asia/Manila)\n\n"
        "Thank you."
    )


def _complete_without_send(database, attendance_id, status, error_code):
    with sqlite3.connect(database, timeout=30) as connection:
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute(
            '''UPDATE "attendance_records"
               SET "smsStatus" = ?, "smsErrorCode" = ?
               WHERE "attendanceId" = ? AND "smsStatus" NOT IN ('queued', 'sent')''',
            (status, error_code, attendance_id),
        )
    return NotificationResult(status, attendance_id, error_code=error_code)


def _claim_notification(attendance_id, database, retry):

    connection = sqlite3.connect(database, timeout=30, isolation_level=None)
    try:
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            '''SELECT a."smsStatus", a."smsIdempotencyKey", a."smsAttemptedAt",
                      a."smsErrorCode",
                      s."studentName", s."parentGuardianPhone", s."isActive",
                      a."recognitionDate", a."recognizedAt", a."recognitionNumber"
               FROM "attendance_records" AS a
               JOIN "students" AS s ON s."studentId" = a."studentId"
               WHERE a."attendanceId" = ?''',
            (attendance_id,),
        ).fetchone()
        if row is None:
            connection.execute("COMMIT")
            return None, NotificationResult("not_found", attendance_id)

        (
            status,
            idempotency_key,
            attempted_at,
            previous_error,
            name,
            phone,
            is_active,
            date_text,
            recognized_at,
            recognition_number,
        ) = row
        if status in (QUEUED, "sent"):
            connection.execute("COMMIT")
            return None, NotificationResult(status, attendance_id)
        if status == "failed" and not retry:
            connection.execute("COMMIT")
            return None, NotificationResult(status, attendance_id)
        if status in ("sending", UNKNOWN) and not retry:
            connection.execute("COMMIT")
            return None, NotificationResult(status, attendance_id)
        if status not in ("pending", "sending", UNKNOWN, "failed"):
            connection.execute("COMMIT")
            return None, NotificationResult("invalid_status", attendance_id)

        now = datetime.now(MANILA)
        if status in ("sending", UNKNOWN):
            try:
                previous_attempt = datetime.fromisoformat(attempted_at)
                if previous_attempt.tzinfo is None or previous_attempt.utcoffset() is None:
                    previous_attempt = previous_attempt.replace(tzinfo=MANILA)
                previous_attempt = previous_attempt.astimezone(MANILA)
            except (TypeError, ValueError):
                connection.execute(
                    '''UPDATE "attendance_records"
                       SET "smsStatus" = 'failed', "smsErrorCode" = 'unsafe_to_retry'
                       WHERE "attendanceId" = ?''',
                    (attendance_id,),
                )
                connection.execute("COMMIT")
                return None, NotificationResult("failed", attendance_id, "unsafe_to_retry")
            if now - previous_attempt > IDEMPOTENCY_WINDOW:
                connection.execute(
                    '''UPDATE "attendance_records"
                       SET "smsStatus" = 'failed', "smsErrorCode" = 'retry_window_expired'
                       WHERE "attendanceId" = ?''',
                    (attendance_id,),
                )
                connection.execute("COMMIT")
                return None, NotificationResult("failed", attendance_id, "retry_window_expired")
            if not idempotency_key:
                connection.execute(
                    '''UPDATE "attendance_records"
                       SET "smsStatus" = 'failed', "smsErrorCode" = 'unsafe_to_retry'
                       WHERE "attendanceId" = ?''',
                    (attendance_id,),
                )
                connection.execute("COMMIT")
                return None, NotificationResult("failed", attendance_id, "unsafe_to_retry")
        elif status == "pending":
            idempotency_key = idempotency_key or str(uuid.uuid4())
            attempted_at = now.isoformat(timespec="microseconds")
        elif status == "failed" and retry:
            if previous_error in ("retry_window_expired", "unsafe_to_retry"):
                connection.execute("COMMIT")
                return None, NotificationResult("failed", attendance_id, previous_error)
            idempotency_key = idempotency_key or str(uuid.uuid4())
            attempted_at = now.isoformat(timespec="microseconds")

        connection.execute(
            '''UPDATE "attendance_records"
               SET "smsStatus" = 'sending', "smsIdempotencyKey" = ?,
                   "smsAttemptedAt" = ?, "smsErrorCode" = NULL
               WHERE "attendanceId" = ?''',
            (idempotency_key, attempted_at, attendance_id),
        )
        connection.execute("COMMIT")
        return {
            "idempotency_key": idempotency_key,
            "attempted_at": attempted_at,
            "student_name": name,
            "phone": phone,
            "is_active": is_active,
            "recognition_date": date_text,
            "recognized_at": recognized_at,
            "recognition_number": recognition_number,
        }, None
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def _finish_attempt(database, attendance_id, idempotency_key, result):
    with sqlite3.connect(database, timeout=30) as connection:
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute(
            '''UPDATE "attendance_records"
               SET "smsStatus" = ?, "smsBatchId" = ?, "smsErrorCode" = ?
               WHERE "attendanceId" = ? AND "smsIdempotencyKey" = ?
                 AND "smsStatus" NOT IN ('queued', 'sent')''',
            (result.status, result.batch_id, result.error_code, attendance_id, idempotency_key),
        )
    return NotificationResult(
        result.status,
        attendance_id,
        error_code=result.error_code,
        batch_id=result.batch_id,
    )


def process_attendance_notification(
    attendance_id,
    database_path=databasePath,
    *,
    retry=False,
    post=None,
):

    database = Path(database_path)
    if not database.is_file():
        return NotificationResult("database_missing", attendance_id, "database_missing")

    claim, early_result = _claim_notification(attendance_id, database, retry)
    if claim is None:
        return early_result

    if claim["is_active"] != 1:
        return _complete_without_send(database, attendance_id, "failed", "inactive_student")
    phone = str(claim["phone"] or "").strip()
    if not phone:
        return _complete_without_send(database, attendance_id, "failed", "missing_phone")
    try:
        message = build_attendance_message(
            claim["student_name"],
            claim["recognition_date"],
            claim["recognized_at"],
            claim["recognition_number"],
        )
    except (TypeError, ValueError):
        return _complete_without_send(database, attendance_id, "failed", "invalid_attendance_data")

    send_result = send_textbee_sms(
        phone,
        message,
        claim["idempotency_key"],
        post=post,
    )
    return _finish_attempt(database, attendance_id, claim["idempotency_key"], send_result)


class SmsNotificationWorker:


    def __init__(self, database_path=databasePath, post=None):
        self.database_path = Path(database_path)
        self.post = post
        self._queue = queue.Queue()
        self._thread = None
        self._lock = threading.Lock()
        self._recovered = threading.Event()

    def start(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()
        return self

    def enqueue(self, attendance_id, retry=False):
        self.start()
        self._queue.put((attendance_id, retry))

    def _recover_pending(self):
        if not self.database_path.is_file():
            return
        try:
            with sqlite3.connect(self.database_path, timeout=30) as connection:
                rows = connection.execute(
                    '''SELECT "attendanceId", "smsStatus" FROM "attendance_records"
                       WHERE "smsStatus" IN ('pending', 'sending', 'unknown')'''
                ).fetchall()
        except sqlite3.Error:
            return
        for attendance_id, status in rows:
            self._queue.put((attendance_id, status in ("sending", "unknown")))

    def _run(self):
        self._recover_pending()
        self._recovered.set()
        while True:
            attendance_id, retry = self._queue.get()
            try:
                process_attendance_notification(
                    attendance_id,
                    self.database_path,
                    retry=retry,
                    post=self.post,
                )
            except Exception:
                pass
            finally:
                self._queue.task_done()

    def wait_until_idle(self):

        self._recovered.wait()
        self._queue.join()


_workers = {}
_workers_lock = threading.Lock()


def start_sms_worker(database_path=databasePath, *, post=None):

    database = Path(database_path).resolve()
    with _workers_lock:
        worker = _workers.get(database)
        if worker is None:
            worker = SmsNotificationWorker(database, post=post)
            _workers[database] = worker
    worker.start()
    return worker


def enqueue_attendance_notification(attendance_id, database_path=databasePath):

    worker = start_sms_worker(database_path)
    worker.enqueue(attendance_id)
    return True


def retry_attendance_notification(attendance_id, database_path=databasePath):

    worker = start_sms_worker(database_path)
    worker.enqueue(attendance_id, retry=True)
    return True


def get_notification_statuses(attendance_ids, database_path=databasePath):

    ids = tuple({int(value) for value in attendance_ids})
    database = Path(database_path)
    if not ids or not database.is_file():
        return {}
    placeholders = ",".join("?" for _ in ids)
    try:
        with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
            rows = connection.execute(
                f'''SELECT "attendanceId", "smsStatus" FROM "attendance_records"
                    WHERE "attendanceId" IN ({placeholders})''',
                ids,
            ).fetchall()
    except sqlite3.Error:
        return {}
    return {attendance_id: status for attendance_id, status in rows}
