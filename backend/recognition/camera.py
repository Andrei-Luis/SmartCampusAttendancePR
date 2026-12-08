import sys
from pathlib import Path
import cv2

projectRoot = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(projectRoot))

from backend.recognition.face_detection import detectFaces

videoCapture = cv2.VideoCapture(2)

while True:
    ret, frame = videoCapture.read()

    if not ret:
        print("Camera cannot be reached")
        break

    rgbFrame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    processedFrame = detectFaces(rgbFrame)
    displayFrame = cv2.cvtColor(processedFrame, cv2.COLOR_RGB2BGR)

    cv2.imshow("CameraOutput", displayFrame)

    if cv2.waitKey(1) == ord("q"):
        break

videoCapture.release()
cv2.destroyAllWindows()