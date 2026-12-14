from .config import load_settings


def main() -> None:
    load_settings()
    print("Engagement workflow scaffold loaded.")
    print("Reply monitoring is not built yet; this job only checks that settings load.")


if __name__ == "__main__":
    main()
