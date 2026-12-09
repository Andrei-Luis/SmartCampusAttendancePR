import argparse
import functools
import os
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import tkinter as tk
from PIL import Image, ImageDraw, ImageFont, ImageTk

from backend.attendance.attendance_manager import (
    ACCEPTED,
    COOLDOWN_ACTIVE,
    DAILY_LIMIT_REACHED,
    INACTIVE_STUDENT,
    UNKNOWN_STUDENT,
    record_recognition,
)
from backend.config import databasePath
from backend.notifications.SmsNotif import (
    get_notification_statuses,
    start_sms_worker,
)
from backend.recognition.face_detection import draw_detections, recognize_faces
from backend.recognition.known_faces import load_known_faces


MANILA = ZoneInfo("Asia/Manila")


@functools.lru_cache(maxsize=64)
def _load_ui_font(size, bold):
    candidates = (
        ("/usr/share/fonts/gnu-free/FreeSansBold.otf", "/usr/share/fonts/gnu-free/FreeSans.otf")
        if bold
        else ("/usr/share/fonts/gnu-free/FreeSans.otf",),
    )
    for path in candidates[0]:
        try:
            return ImageFont.truetype(path, size=max(10, int(size)))
        except OSError:
            continue
    return ImageFont.load_default()


class ImageTextLabel(tk.Label):


    def __init__(self, parent, *, text, size, weight, fg, bg, anchor, wraplength=0, line_spacing=5):
        self._text_value = text
        self._font_size = size
        self._bold = weight == "bold"
        self._text_color = fg
        self._background_color = bg
        self._wraplength = wraplength
        self._line_spacing = line_spacing
        self._photo = None
        super().__init__(parent, text="", image="", bg=bg, fg=fg, anchor=anchor, bd=0, padx=0, pady=0)
        self._render_text()

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if not isinstance(cnf, dict):
                return super().configure(cnf, **kwargs)
            kwargs = {**cnf, **kwargs}
        text_changed = False
        if "text" in kwargs:
            self._text_value = str(kwargs.pop("text"))
            text_changed = True
        if "fg" in kwargs or "foreground" in kwargs:
            self._text_color = kwargs.get("fg", kwargs.get("foreground"))
            text_changed = True
        if "wraplength" in kwargs:
            self._wraplength = kwargs.pop("wraplength")
            text_changed = True
        if "bg" in kwargs or "background" in kwargs:
            self._background_color = kwargs.get("bg", kwargs.get("background"))
            text_changed = True
        if kwargs:
            super().configure(**kwargs)
        if text_changed:
            self._render_text()

    config = configure

    def _render_text(self):
        font = _load_ui_font(self._font_size, self._bold)
        draw_probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        max_width = max(80, int(self._wraplength)) if self._wraplength else 0
        lines = []
        for paragraph in self._text_value.split("\n"):
            words = paragraph.split()
            if not words:
                lines.append("")
                continue
            line = words[0]
            for word in words[1:]:
                proposed = f"{line} {word}"
                if max_width and draw_probe.textbbox((0, 0), proposed, font=font)[2] > max_width:
                    lines.append(line)
                    line = word
                else:
                    line = proposed
            lines.append(line)

        boxes = [draw_probe.textbbox((0, 0), line or " ", font=font) for line in lines]
        widths = [max(0, int(box[2] - box[0])) for box in boxes]
        line_heights = [max(10, int(box[3] - box[1])) + self._line_spacing for box in boxes]
        max_line_width = max(widths, default=1)
        width = max(1, min(max_line_width + 4, max_width or max_line_width + 4))
        height = max(1, sum(line_heights))
        image = Image.new("RGB", (width, height), self._background_color)
        drawing = ImageDraw.Draw(image)
        y = 0
        for line, box, line_height in zip(lines, boxes, line_heights):
            drawing.text((2 - box[0], y - box[1]), line, fill=self._text_color, font=font)
            y += line_height
        self._photo = ImageTk.PhotoImage(image=image)
        super().configure(image=self._photo, text="", compound="center")

WAITING = "Waiting for student"
RECOGNIZED = "Recognized"
UNKNOWN_FACE = "Unknown face"
COOLDOWN_LABEL = "Cooldown active"
DAILY_LIMIT_LABEL = "Daily limit reached"
SMS_QUEUED_LABEL = "SMS queued"
SMS_FAILED_LABEL = "SMS failed"


@dataclass
class _VisibilityState:
    absent_since: float | None = None
    armed: bool = False


class RecognitionEventGate:


    def __init__(self, leave_seconds=3.0):
        if leave_seconds <= 0:
            raise ValueError("leave_seconds must be greater than zero")
        self.leave_seconds = float(leave_seconds)
        self._students = {}

    def update(self, visible_student_ids, now=None):
        now = time.monotonic() if now is None else float(now)
        visible = {int(student_id) for student_id in visible_student_ids}
        new_events = []

        for student_id, state in self._students.items():
            if state.armed:
                continue
            if student_id in visible:
                if state.absent_since is not None and now - state.absent_since >= self.leave_seconds:
                    state.armed = True
            else:
                if state.absent_since is None:
                    state.absent_since = now
                if now - state.absent_since >= self.leave_seconds:
                    state.armed = True

        for student_id in sorted(visible):
            state = self._students.get(student_id)
            if state is None:
                self._students[student_id] = _VisibilityState()
                new_events.append(student_id)
                continue
            if state.armed:
                new_events.append(student_id)
                state.armed = False
            state.absent_since = None
        return new_events


@dataclass(frozen=True)
class AttendanceEventView:
    student_id: int
    student_name: str
    section_name: str
    attendance_status: str
    recognition_number: int | None = None
    recognition_date: str | None = None
    recognized_at: str | None = None
    attendance_id: int | None = None
    sms_status: str | None = None


@dataclass(frozen=True)
class CurrentFaceView:
    location: tuple
    student_id: int | None
    student_name: str | None
    section_name: str | None
    status: str
    time_in_at: str | None = None
    time_out_at: str | None = None


@dataclass(frozen=True)
class KioskViewSnapshot:
    camera_active: bool
    camera_error: str | None
    current_faces: tuple
    recent_events: tuple
    known_face_count: int
    processing_error: str | None


def load_attendance_times(database_path):
    database = Path(database_path)
    if not database.is_file():
        return {}
    today = datetime.now(MANILA).date().isoformat()
    try:
        with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
            rows = connection.execute(
                '''SELECT "studentId", "recognitionNumber", "recognizedAt"
                   FROM "attendance_records" WHERE "recognitionDate" = ?
                   ORDER BY "attendanceId"''',
                (today,),
            ).fetchall()
    except sqlite3.Error:
        return {}
    times = {}
    for student_id, number, recognized_at in rows:
        times.setdefault(int(student_id), {})[int(number)] = recognized_at
    return times


def event_status_label(event):
    if event.attendance_status == COOLDOWN_ACTIVE:
        return COOLDOWN_LABEL
    if event.attendance_status == DAILY_LIMIT_REACHED:
        return DAILY_LIMIT_LABEL
    if event.attendance_status == UNKNOWN_STUDENT or event.attendance_status == INACTIVE_STUDENT:
        return UNKNOWN_FACE
    if event.attendance_status != ACCEPTED:
        return "Recognition error"
    attendance_type = {1: "Time In", 2: "Time Out"}.get(
        event.recognition_number,
        RECOGNIZED,
    )
    sms_status = {
        "queued": SMS_QUEUED_LABEL,
        "failed": SMS_FAILED_LABEL,
        "unknown": "SMS status unknown",
        "pending": "SMS pending",
        "sending": "SMS sending",
    }.get(event.sms_status)
    return f"{attendance_type} · {sms_status}" if sms_status else attendance_type


def camera_indicator_text(active):
    return "CAMERA ACTIVE" if active else "CAMERA INACTIVE"


def camera_placeholder_text(active, _error=None):
    return "Waiting for student" if active else ""


def format_manila_clock(now=None):
    now = datetime.now(MANILA) if now is None else now.astimezone(MANILA)
    return now.strftime("%B %d, %Y"), now.strftime("%I:%M:%S %p")


class KioskState:


    def __init__(self, known_face_count=0, attendance_times=None):
        self._lock = threading.Lock()
        self._camera_active = False
        self._camera_error = None
        self._processing_error = None
        self._known_face_count = known_face_count
        self._current_faces = ()
        self._recent_events = deque(maxlen=6)
        self._latest_by_student = {}
        self._attendance_date = datetime.now(MANILA).date().isoformat()
        self._attendance_times = {
            int(student_id): dict(times)
            for student_id, times in (attendance_times or {}).items()
        }

    def set_camera(self, active, error=None):
        with self._lock:
            self._camera_active = bool(active)
            self._camera_error = error
            if not active:
                self._current_faces = ()

    def set_processing_error(self, error):
        with self._lock:
            self._processing_error = error

    def add_attendance_event(self, event):
        with self._lock:
            if event.attendance_id is not None:
                event = AttendanceEventView(
                    **{
                        **event.__dict__,
                        "sms_status": event.sms_status or "pending",
                    }
                )
            self._recent_events.appendleft(event)
            self._latest_by_student[event.student_id] = event
            today = datetime.now(MANILA).date().isoformat()
            if today != self._attendance_date:
                self._attendance_date = today
                self._attendance_times.clear()
            if (
                event.attendance_id is not None
                and event.recognized_at
                and event.recognition_date == self._attendance_date
                and event.recognition_number in (1, 2)
            ):
                self._attendance_times.setdefault(event.student_id, {})[
                    event.recognition_number
                ] = event.recognized_at

    def update_sms_status(self, attendance_id, status):
        with self._lock:
            for student_id, event in tuple(self._latest_by_student.items()):
                if event.attendance_id == attendance_id:
                    self._latest_by_student[student_id] = AttendanceEventView(
                        **{**event.__dict__, "sms_status": status}
                    )
            updated = []
            for event in self._recent_events:
                if event.attendance_id == attendance_id:
                    event = AttendanceEventView(
                        **{**event.__dict__, "sms_status": status}
                    )
                updated.append(event)
            self._recent_events = deque(updated, maxlen=6)

    def set_current_faces(self, detections):
        with self._lock:
            today = datetime.now(MANILA).date().isoformat()
            if today != self._attendance_date:
                self._attendance_date = today
                self._attendance_times.clear()
            faces = []
            for detection in detections:
                student = detection.student
                if student is None:
                    faces.append(CurrentFaceView(detection.location, None, None, None, UNKNOWN_FACE))
                    continue
                last_event = self._latest_by_student.get(student.student_id)
                status = event_status_label(last_event) if last_event else RECOGNIZED
                faces.append(
                    CurrentFaceView(
                        detection.location,
                        student.student_id,
                        student.student_name,
                        student.section_name,
                        status,
                        self._attendance_times.get(student.student_id, {}).get(1),
                        self._attendance_times.get(student.student_id, {}).get(2),
                    )
                )
            self._current_faces = tuple(faces)

    def snapshot(self):
        with self._lock:
            return KioskViewSnapshot(
                self._camera_active,
                self._camera_error,
                self._current_faces,
                tuple(self._recent_events),
                self._known_face_count,
                self._processing_error,
            )


class SmsStatusMonitor:


    _terminal = {"queued", "sent", "failed", "unknown"}

    def __init__(self, database_path, on_status, interval=0.5):
        self.database_path = Path(database_path)
        self.on_status = on_status
        self.interval = interval
        self._ids = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def watch(self, attendance_id):
        with self._lock:
            self._ids.add(int(attendance_id))

    def start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)

    def _run(self):
        while not self._stop.wait(self.interval):
            with self._lock:
                ids = tuple(self._ids)
            if not ids:
                continue
            statuses = get_notification_statuses(ids, self.database_path)
            for attendance_id, status in statuses.items():
                self.on_status(attendance_id, status)
                if status in self._terminal:
                    with self._lock:
                        self._ids.discard(attendance_id)


class FrameBuffer:


    def __init__(self):
        self._lock = threading.Lock()
        self._frame = None
        self._sequence = 0
        self._detections = ()
        self._camera_active = False
        self._camera_error = None

    def set_camera(self, active, error=None):
        with self._lock:
            self._camera_active = bool(active)
            self._camera_error = error
            if not active:
                self._detections = ()

    def publish(self, frame):
        with self._lock:
            self._frame = frame
            self._sequence += 1
            return self._sequence

    def set_detections(self, detections):
        with self._lock:
            self._detections = tuple(detections)

    def latest_raw(self):
        with self._lock:
            frame = None if self._frame is None else self._frame.copy()
            return frame, self._sequence, self._camera_active, self._camera_error

    def latest_display(self):
        with self._lock:
            frame = None if self._frame is None else self._frame.copy()
            return frame, self._detections, self._camera_active, self._camera_error


class CameraCaptureWorker:
    def __init__(
        self,
        frame_buffer,
        state,
        device_index=1,
        retry_seconds=2.0,
        capture_factory=cv2.VideoCapture,
    ):
        self.frame_buffer = frame_buffer
        self.state = state
        self.device_index = device_index
        self.retry_seconds = retry_seconds
        self.capture_factory = capture_factory
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)

    def _set_status(self, active, error):
        self.frame_buffer.set_camera(active, error)
        self.state.set_camera(active, error)

    def _run(self):
        while not self._stop.is_set():
            capture = None
            try:
                capture = self.capture_factory(self.device_index)
                if not capture.isOpened():
                    self._set_status(False, None)
                    capture.release()
                    self._stop.wait(self.retry_seconds)
                    continue
                try:
                    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass
                self._set_status(True, None)
                while not self._stop.is_set():
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        self._set_status(False, None)
                        break
                    self.frame_buffer.publish(frame)
            except Exception:
                self._set_status(False, None)
            finally:
                if capture is not None:
                    try:
                        capture.release()
                    except Exception:
                        pass
            if not self._stop.is_set():
                self._stop.wait(self.retry_seconds)
        self._set_status(False, None)


class RecognitionPipeline:


    def __init__(
        self,
        known_faces,
        database_path,
        state,
        sms_monitor,
        leave_seconds=3.0,
        detector=recognize_faces,
        attendance_recorder=record_recognition,
    ):
        self.known_faces = tuple(known_faces)
        self.database_path = Path(database_path)
        self.state = state
        self.sms_monitor = sms_monitor
        self.detector = detector
        self.attendance_recorder = attendance_recorder
        self.event_gate = RecognitionEventGate(leave_seconds)

    def process_frame(self, bgr_frame, *, monotonic_now=None):
        rgb_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        detections = self.detector(rgb_frame, self.known_faces)
        visible_students = {
            detection.student.student_id
            for detection in detections
            if detection.student is not None
        }
        event_ids = self.event_gate.update(visible_students, monotonic_now)

        for student_id in event_ids:
            detection = next(
                face for face in detections
                if face.student is not None and face.student.student_id == student_id
            )
            student = detection.student
            try:
                attendance = self.attendance_recorder(
                    student_id,
                    database_path=self.database_path,
                )
                event = AttendanceEventView(
                    student_id=student_id,
                    student_name=student.student_name,
                    section_name=student.section_name,
                    attendance_status=attendance.status,
                    recognition_number=attendance.recognition_number,
                    recognition_date=attendance.recognition_date,
                    recognized_at=attendance.recognized_at,
                    attendance_id=attendance.attendance_id,
                    sms_status="pending" if attendance.accepted else None,
                )
                self.state.add_attendance_event(event)
                if attendance.accepted and attendance.attendance_id is not None:
                    self.sms_monitor.watch(attendance.attendance_id)
            except Exception:
                self.state.add_attendance_event(
                    AttendanceEventView(
                        student_id,
                        student.student_name,
                        student.section_name,
                        "attendance_error",
                    )
                )

        self.state.set_current_faces(detections)
        return detections


class RecognitionWorker:
    def __init__(self, frame_buffer, state, pipeline):
        self.frame_buffer = frame_buffer
        self.state = state
        self.pipeline = pipeline
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)

    def _run(self):
        last_sequence = 0
        while not self._stop.is_set():
            frame, sequence, camera_active, _ = self.frame_buffer.latest_raw()
            if not camera_active or frame is None or sequence == last_sequence:
                self._stop.wait(0.02)
                continue
            last_sequence = sequence
            try:
                detections = self.pipeline.process_frame(frame)
                _, _, camera_active, _ = self.frame_buffer.latest_raw()
                self.frame_buffer.set_detections(detections if camera_active else ())
                if not camera_active:
                    self.state.set_current_faces(())
                self.state.set_processing_error(None)
            except Exception:
                self.frame_buffer.set_detections(())
                self.state.set_processing_error("Face detection is temporarily unavailable")


class KioskApp:
    BG = "#081522"
    PANEL = "#102437"
    PANEL_ALT = "#142c42"
    TEXT = "#eff6fb"
    MUTED = "#9db1c2"
    ACCENT = "#3bb7a4"
    GREEN = "#43c790"
    AMBER = "#f3b94f"
    RED = "#f17171"

    def __init__(
        self,
        root,
        database_path=databasePath,
        device_index=1,
        leave_seconds=3.0,
        capture_factory=cv2.VideoCapture,
    ):
        self.root = root
        self.database_path = Path(database_path)
        self.root.title("Smart Campus Attendance")
        self.root.configure(bg=self.BG)
        self.root.geometry("1440x900")
        self.root.minsize(1000, 650)
        self._fullscreen = False
        self.root.bind("<F11>", self._toggle_fullscreen)
        self.root.bind("<Escape>", self._escape_fullscreen)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        known_faces = load_known_faces(self.database_path)
        self.state = KioskState(
            len(known_faces),
            attendance_times=load_attendance_times(self.database_path),
        )
        self.frame_buffer = FrameBuffer()
        self.sms_monitor = SmsStatusMonitor(
            self.database_path,
            self.state.update_sms_status,
        ).start()

        start_sms_worker(self.database_path)

        pipeline = RecognitionPipeline(
            known_faces,
            self.database_path,
            self.state,
            self.sms_monitor,
            leave_seconds=leave_seconds,
        )
        self.capture_worker = CameraCaptureWorker(
            self.frame_buffer,
            self.state,
            device_index=device_index,
            capture_factory=capture_factory,
        ).start()
        self.recognition_worker = RecognitionWorker(
            self.frame_buffer,
            self.state,
            pipeline,
        ).start()
        self._photo = None
        self._build_ui()
        self._update_clock()
        self._render()

    def _label(self, parent, text="", *, size=12, weight="normal", color=None, **options):
        return ImageTextLabel(
            parent,
            text=text,
            bg=options.pop("bg", self.PANEL),
            fg=color or self.TEXT,
            size=size,
            weight=weight,
            anchor=options.pop("anchor", "w"),
            wraplength=options.pop("wraplength", 0),
            line_spacing=options.pop("line_spacing", 5),
        )

    def _build_ui(self):
        self.root.rowconfigure(1, weight=1)
        self.root.columnconfigure(0, weight=1)

        header = tk.Frame(self.root, bg=self.BG, padx=28, pady=18)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        self._label(
            header,
            "SMART CAMPUS ATTENDANCE",
            size=23,
            weight="bold",
            color=self.TEXT,
            bg=self.BG,
        ).grid(row=0, column=0, sticky="w")
        self._label(
            header,
            "LIVE RECOGNITION KIOSK",
            size=12,
            weight="bold",
            color=self.MUTED,
            bg=self.BG,
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

        self.camera_indicator = self._label(
            header,
            "●  CAMERA INACTIVE",
            size=13,
            weight="bold",
            color=self.RED,
            bg=self.BG,
            anchor="e",
        )
        self.camera_indicator.grid(row=0, column=1, rowspan=2, sticky="e")

        body = tk.Frame(self.root, bg=self.BG, padx=22, pady=0)
        body.grid(row=1, column=0, sticky="nsew", pady=(0, 22))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=13, uniform="body")
        body.columnconfigure(1, weight=7, uniform="body")

        feed_shell = tk.Frame(body, bg="#020910", highlightthickness=1, highlightbackground="#233c50")
        feed_shell.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        feed_shell.rowconfigure(0, weight=1)
        feed_shell.columnconfigure(0, weight=1)
        self.feed_label = tk.Label(
            feed_shell,
            text="Starting camera…",
            bg="#020910",
            fg=self.MUTED,
            font=("fixed", 22, "bold"),
            compound="center",
        )
        self.feed_label.grid(row=0, column=0, sticky="nsew")

        side = tk.Frame(body, bg=self.PANEL, padx=24, pady=22)
        side.grid(row=0, column=1, sticky="nsew")
        side.columnconfigure(0, weight=1)
        side.bind("<Configure>", self._resize_side_labels)

        self.date_label = self._label(side, size=21, color=self.MUTED)
        self.date_label.grid(row=0, column=0, sticky="w")
        self.time_label = self._label(side, size=46, weight="bold", color=self.TEXT)
        self.time_label.grid(row=1, column=0, sticky="w", pady=(2, 18))
        self._label(side, "RECOGNITION STATUS", size=16, weight="bold", color=self.MUTED).grid(
            row=2, column=0, sticky="w"
        )
        self.status_label = self._label(side, WAITING, size=28, weight="bold", color=self.ACCENT, wraplength=390)
        self.status_label.grid(row=3, column=0, sticky="w", pady=(6, 22))

        self._label(side, "CURRENTLY VISIBLE", size=16, weight="bold", color=self.MUTED).grid(
            row=4, column=0, sticky="w"
        )
        self.faces_label = self._label(
            side,
            "No student detected",
            size=21,
            color=self.TEXT,
            wraplength=390,
            line_spacing=12,
        )
        self.faces_label.grid(row=5, column=0, sticky="nw", pady=(7, 20))

    def _resize_side_labels(self, event):
        wraplength = max(220, event.width - 52)
        for label in (
            self.status_label,
            self.faces_label,
        ):
            label.configure(wraplength=wraplength)

    def _update_clock(self):
        date_text, time_text = format_manila_clock()
        self.date_label.configure(text=date_text)
        self.time_label.configure(text=time_text)
        self.root.after(250, self._update_clock)

    def _toggle_fullscreen(self, _event=None):
        self._fullscreen = not self._fullscreen
        self.root.attributes("-fullscreen", self._fullscreen)
        return "break"

    def _escape_fullscreen(self, _event=None):
        if self._fullscreen:
            self._fullscreen = False
            self.root.attributes("-fullscreen", False)
            return "break"
        self.close()
        return "break"

    def _render(self):
        snapshot = self.state.snapshot()
        if snapshot.camera_active:
            self.camera_indicator.configure(text=camera_indicator_text(True), fg=self.GREEN)
        else:
            self.camera_indicator.configure(text=camera_indicator_text(False), fg=self.RED)

        frame, detections, camera_active, camera_error = self.frame_buffer.latest_display()
        if frame is None or not camera_active:
            self.feed_label.configure(
                image="",
                text=camera_placeholder_text(camera_active, camera_error),
            )
            self._photo = None
        else:
            display = draw_detections(frame, detections)
            image = Image.fromarray(cv2.cvtColor(display, cv2.COLOR_BGR2RGB))
            target_width = max(320, self.feed_label.winfo_width())
            target_height = max(240, self.feed_label.winfo_height())
            image.thumbnail((target_width, target_height), Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(image=image)
            self.feed_label.configure(image=self._photo, text="")

        status = self._recognition_status(snapshot)
        color = self.ACCENT
        if status in (UNKNOWN_FACE, COOLDOWN_LABEL, DAILY_LIMIT_LABEL, SMS_FAILED_LABEL):
            color = self.AMBER if status in (COOLDOWN_LABEL, DAILY_LIMIT_LABEL) else self.RED
        self.status_label.configure(text=status, fg=color)

        if snapshot.current_faces:
            face_lines = []
            for face in snapshot.current_faces[:4]:
                if face.student_id is None:
                    face_lines.append(UNKNOWN_FACE)
                else:
                    time_in = self._format_attendance_time(face.time_in_at)
                    time_out = self._format_attendance_time(face.time_out_at)
                    face_lines.append(
                        f"Name: {face.student_name}\n"
                        f"Section: {face.section_name}\n"
                        f"Status: {face.status}\n"
                        f"Time In: {time_in}\n"
                        f"Time Out: {time_out}"
                    )
            if len(snapshot.current_faces) > 4:
                face_lines.append(f"+ {len(snapshot.current_faces) - 4} more")
            self.faces_label.configure(text="\n\n".join(face_lines))
        elif snapshot.camera_active:
            self.faces_label.configure(text="No student detected")
        else:
            self.faces_label.configure(text="No student detected")

        self.root.after(35, self._render)

    @staticmethod
    def _format_attendance_time(value):
        if not value:
            return "—"
        try:
            return datetime.fromisoformat(value).astimezone(MANILA).strftime("%I:%M:%S %p")
        except (TypeError, ValueError):
            return str(value)

    @staticmethod
    def _recognition_status(snapshot):
        if not snapshot.camera_active:
            return WAITING
        if not snapshot.current_faces:
            return WAITING
        known_faces = [face for face in snapshot.current_faces if face.student_id is not None]
        if not known_faces:
            return UNKNOWN_FACE
        return known_faces[0].status

    def close(self):
        self.capture_worker.stop()
        self.recognition_worker.stop()
        self.sms_monitor.stop()
        self.root.destroy()


def main(argv=None, camera_index=1):
    parser = argparse.ArgumentParser(description="Run the Smart Campus Attendance kiosk")
    parser.add_argument(
        "--rearm-seconds",
        type=float,
        default=float(os.getenv("SMARTCAMPUS_REARM_SECONDS", "3")),
        help="seconds a student must be absent before another event can be generated",
    )
    args = parser.parse_args(argv)
    root = tk.Tk()
    KioskApp(
        root,
        database_path=databasePath,
        device_index=camera_index,
        leave_seconds=args.rearm_seconds,
    )
    root.mainloop()

