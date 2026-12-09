from backend.database.db import db
from sqlalchemy import CheckConstraint, UniqueConstraint

class Section(db.Model):
    __tablename__ = "sections"

    sectionId = db.Column(db.Integer, primary_key=True)
    sectionName = db.Column(db.String(100), nullable=False, unique=True)

class Student(db.Model):
    __tablename__ = "students"

    studentId = db.Column(db.Integer, primary_key=True)
    studentName = db.Column(db.String(100), nullable=False)    
    sectionId = db.Column(db.Integer, db.ForeignKey("sections.sectionId") , nullable=False)    
    isActive = db.Column(db.Boolean, default=True)
    parentGuardianName = db.Column(db.String(150), nullable=True)
    parentGuardianPhone = db.Column(db.String(40), nullable=True)

class FaceEncoding(db.Model):
    __tablename__ = "face_encodings"

    encodingId = db.Column(db.Integer, primary_key=True)
    studentId = db.Column(db.Integer, db.ForeignKey("students.studentId") , nullable=False)
    encodingData = db.Column(db.LargeBinary, nullable=False)


class AttendanceRecord(db.Model):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint(
            "studentId", "recognitionDate", "recognitionNumber",
            name="uq_attendance_student_date_number",
        ),
        CheckConstraint("recognitionNumber IN (1, 2)", name="ck_attendance_recognition_number"),
    )

    attendanceId = db.Column(db.Integer, primary_key=True)
    studentId = db.Column(db.Integer, db.ForeignKey("students.studentId"), nullable=False)
    recognitionDate = db.Column(db.String(10), nullable=False)
    recognizedAt = db.Column(db.String(40), nullable=False)
    recognitionNumber = db.Column(db.Integer, nullable=False)
    smsStatus = db.Column(db.String(32), nullable=False, default="pending")
    smsIdempotencyKey = db.Column(db.String(64), nullable=True)
    smsAttemptedAt = db.Column(db.String(40), nullable=True)
    smsBatchId = db.Column(db.String(100), nullable=True)
    smsErrorCode = db.Column(db.String(48), nullable=True)
