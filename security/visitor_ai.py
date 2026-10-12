import cv2
import json

visitor_model = cv2.face.LBPHFaceRecognizer_create()
visitor_model.read("trainer1/trainer.yml")

with open("labels.json", "r") as f:
    labels = json.load(f)


def recognize(face):

    label, confidence = visitor_model.predict(face)

    person = labels.get(str(label))

    # Only accept Visitor labels
    if (
        confidence < 55
        and person
        and person.get("person_type") == "Visitor"
    ):
        return person["person_name"], confidence

    return None, confidence