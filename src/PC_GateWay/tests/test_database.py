from app.storage.database import Database


def main():
    db = Database()

    if not db.connect():
        return

    if db.initialize():
        print("\nDATABASE TEST: PASS")

    db.close()


if __name__ == "__main__":
    main()
