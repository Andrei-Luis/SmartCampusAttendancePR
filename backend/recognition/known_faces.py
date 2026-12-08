import cv2
import face_recognition

person1Image = face_recognition.load_image_file("backend/recognition/TestFaces/LinusTorvalds.jpg")
person1Encoding = face_recognition.face_encodings(person1Image)[0]

person2Image = face_recognition.load_image_file("backend/recognition/TestFaces/AndreiLuis.jpg")
person2Encoding = face_recognition.face_encodings(person2Image)[0]

knownFaceEncodings = [person1Encoding, person2Encoding]
knownFaceNames = ["Linus", "Andrei Luis"]

print("Number of known people:", len(knownFaceNames))