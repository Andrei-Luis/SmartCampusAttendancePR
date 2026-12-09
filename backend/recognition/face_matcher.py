import face_recognition
import numpy as np

from backend.recognition.known_faces import FACE_ENCODING_LENGTH


UNKNOWN_FACE = "Unknown"


def matchFace(knownFaces, faceEncoding, knownFaceNames=None):

    try:
        probe = np.asarray(faceEncoding, dtype=np.float64)
    except (TypeError, ValueError):
        return UNKNOWN_FACE
    if probe.shape != (FACE_ENCODING_LENGTH,) or not np.isfinite(probe).all():
        return UNKNOWN_FACE

    legacy_names = knownFaceNames
    if legacy_names is not None:
        candidates = list(knownFaces)
        if len(candidates) != len(legacy_names):
            return UNKNOWN_FACE
    else:
        records = list(knownFaces) if knownFaces is not None else []
        candidates = []
        record_indexes = []
        for index, record in enumerate(records):
            encoding = getattr(record, "encoding", None)
            if encoding is None:
                continue
            try:
                candidate = np.asarray(encoding, dtype=np.float64)
            except (TypeError, ValueError):
                continue
            if candidate.shape != (FACE_ENCODING_LENGTH,) or not np.isfinite(candidate).all():
                continue
            candidates.append(candidate)
            record_indexes.append(index)
        if not candidates:
            return UNKNOWN_FACE

    if legacy_names is not None:
        valid_candidates = []
        valid_names = []
        for candidate, name in zip(candidates, legacy_names):
            try:
                array = np.asarray(candidate, dtype=np.float64)
            except (TypeError, ValueError):
                continue
            if array.shape == (FACE_ENCODING_LENGTH,) and np.isfinite(array).all():
                valid_candidates.append(array)
                valid_names.append(name)
        candidates = valid_candidates
        if not candidates:
            return UNKNOWN_FACE

    try:
        matches = face_recognition.compare_faces(candidates, probe)
        distances = face_recognition.face_distance(candidates, probe)
    except (TypeError, ValueError, IndexError):
        return UNKNOWN_FACE
    if len(distances) == 0:
        return UNKNOWN_FACE

    best_match_index = int(np.argmin(distances))
    if not matches[best_match_index]:
        return UNKNOWN_FACE
    if legacy_names is not None:
        return valid_names[best_match_index]

    return records[record_indexes[best_match_index]]
