from backend.database.db import db
from sqlalchemy import Integer, String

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

class FaceEncoding(db.Model):
    __tablename__ = "face_encodings"

    encodingId = db.Column(db.Integer, primary_key=True)
    studentId = db.Column(db.Integer, db.ForeignKey("students.studentId") , nullable=False)
    encodingData = db.Column(db.LargeBinary, nullable=False)

    