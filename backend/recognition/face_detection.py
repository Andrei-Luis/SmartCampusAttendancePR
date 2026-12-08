import face_recognition
import cv2

from backend.recognition.face_matcher import matchFace
from backend.recognition.known_faces import knownFaceEncodings, knownFaceNames


def detectFaces(rgbFrame):
    faceLocations = face_recognition.face_locations(rgbFrame)
    faceEncodings = face_recognition.face_encodings(rgbFrame, faceLocations)

    for faceLocation, faceEncoding in zip(faceLocations, faceEncodings):

        name = matchFace(knownFaceEncodings, faceEncoding, knownFaceNames)

        top, right, bottom, left = faceLocation

        cv2.rectangle(rgbFrame, (left, top), (right, bottom), (0, 255, 0), 5)

        cv2.putText(rgbFrame, name, (left, top - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

    return rgbFrame