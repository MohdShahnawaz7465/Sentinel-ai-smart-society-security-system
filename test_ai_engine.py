import cv2
from security.ai_security_engine import recognize_person

camera = cv2.VideoCapture(0)

while True:

    ret, frame = camera.read()

    results = recognize_person(frame)

    print(results)

    cv2.imshow("Test", frame)

    if cv2.waitKey(1) == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()