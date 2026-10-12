import cv2
import json

family_model = cv2.face.LBPHFaceRecognizer_create()
family_model.read("trainer1/trainer.yml")

with open("labels.json", "r") as f:
    labels = json.load(f)


def recognize(face):

    label, confidence = family_model.predict(face)

    person = labels.get(str(label))

    if (
        confidence < 55
        and person
        and person.get("person_type") == "Family Member"
    ):
        return person["person_name"], confidence

    return None, confidence