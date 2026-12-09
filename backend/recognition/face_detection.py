from dataclasses import dataclass

import cv2
import face_recognition

from backend.recognition.face_matcher import UNKNOWN_FACE, matchFace
from backend.recognition.known_faces import KnownFace, knownFaces


@dataclass(frozen=True)
class DetectedFace:
    location: tuple
    student: KnownFace | None


def recognize_faces(rgb_frame, known_faces=None):

    faces_to_match = knownFaces if known_faces is None else known_faces
    face_locations = face_recognition.face_locations(rgb_frame)
    face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

    detections = []
    for index, location in enumerate(face_locations):
        student = None
        if index < len(face_encodings):
            match = matchFace(faces_to_match, face_encodings[index])
            student = match if isinstance(match, KnownFace) else None
        detections.append(DetectedFace(tuple(location), student))
    return detections


def draw_detections(frame, detections, *, rgb=False):

    recognized_color = (45, 190, 120)
    unknown_color = (45, 150, 235)
    if rgb:
        recognized_color = recognized_color[::-1]
        unknown_color = unknown_color[::-1]

    for detection in detections:
        top, right, bottom, left = detection.location
        if detection.student is None:
            color = unknown_color
            label_lines = [UNKNOWN_FACE]
        else:
            label_lines = [detection.student.student_name, detection.student.section_name]
            color = recognized_color

        frame_height, frame_width = frame.shape[:2]
        left, right = max(0, left), min(frame_width - 1, right)
        top, bottom = max(0, top), min(frame_height - 1, bottom)
        cv2.rectangle(frame, (left, top), (right, bottom), color, 3)

        font = cv2.FONT_HERSHEY_SIMPLEX
        scale, thickness = 0.68, 2
        max_text_width = max(120, frame_width - 24)
        line_height = cv2.getTextSize("Ag", font, scale, thickness)[0][1] + 10
        measured = [cv2.getTextSize(line, font, scale, thickness)[0][0] for line in label_lines]
        if max(measured, default=0) > max_text_width:
            scale *= max_text_width / max(measured)
            measured = [cv2.getTextSize(line, font, scale, thickness)[0][0] for line in label_lines]
            line_height = cv2.getTextSize("Ag", font, scale, thickness)[0][1] + 10

        label_width = min(max(measured, default=0) + 20, frame_width)
        face_center_x = (left + right) // 2
        label_x = face_center_x - label_width // 2
        label_x = min(max(0, label_x), max(0, frame_width - label_width))
        label_height = line_height * len(label_lines) + 8
        label_y = bottom + 8
        if label_y + label_height > frame_height:
            label_y = max(0, top - label_height)
        cv2.rectangle(
            frame,
            (label_x, label_y),
            (min(frame_width - 1, label_x + label_width), min(frame_height - 1, label_y + label_height)),
            color,
            cv2.FILLED,
        )
        for line_number, line in enumerate(label_lines):
            baseline = label_y + 5 + (line_number + 1) * line_height - 3
            cv2.putText(
                frame,
                line,
                (label_x + 10, min(frame_height - 2, baseline)),
                font,
                scale,
                (255, 255, 255),
                thickness,
                cv2.LINE_AA,
            )
    return frame


def detectFaces(rgbFrame, known_faces=None):

    detections = recognize_faces(rgbFrame, known_faces)
    return draw_detections(rgbFrame, detections, rgb=True)
