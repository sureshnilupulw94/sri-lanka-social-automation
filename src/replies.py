from .config import load_settings


def main() -> None:
    settings = load_settings()
    print("Engagement workflow scaffold loaded.")
    print("Reply monitoring should remain in REVIEW until platform-specific reply listing is verified.")
    print(f"MAX_REPLIES_PER_RUN={settings.max_replies_per_run}")


if __name__ == "__main__":
    main()
