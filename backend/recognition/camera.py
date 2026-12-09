CAMERA_DEVICE_INDEX = 1


def main(argv=None):
    from backend.recognition.kiosk import main as run_kiosk

    run_kiosk(argv, camera_index=CAMERA_DEVICE_INDEX)


if __name__ == "__main__":
    main()
