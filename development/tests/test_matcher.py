import numpy as np
from backend.recognition.face_matcher import matchFace


def test_matchFace():

    knownFaceEncodings = [
        np.zeros(128),
        np.ones(128),
        np.full(128, 0.5)
    ]

    faceEncoding = np.full(128, 0.48)

    result = matchFace(knownFaceEncodings, faceEncoding)

    assert result == 2

def test_unknownFace():

    knownFaceEncodings = [
        np.zeros(128),
        np.ones(128),
        np.full(128, 0.5)
    ]

    faceEncoding = np.full(128, 10.0)

    result = matchFace(knownFaceEncodings, faceEncoding)

    assert result is None

def test_emptyKnownFaces():

    knownFaceEncodings = []
    faceEncoding = np.zeros(128)

    result = matchFace(knownFaceEncodings, faceEncoding)

    assert result is None    
