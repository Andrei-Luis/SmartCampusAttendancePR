import face_recognition
import numpy as np


def matchFace(knownFaceEncodings, faceEncoding, knownFaceNames):

    matches = face_recognition.compare_faces(knownFaceEncodings, faceEncoding)

    name = "Unknown"

    faceDistances = face_recognition.face_distance(knownFaceEncodings, faceEncoding)

    if len(faceDistances) > 0:
        bestMatchIndex = np.argmin(faceDistances)

        if matches[bestMatchIndex]:
            name = knownFaceNames[bestMatchIndex]

    return name