import os
import unittest

from app.repository import create_listing_repository_from_env


class RepositoryFactoryTests(unittest.TestCase):
    def test_non_postgres_backend_is_rejected(self) -> None:
        previous_backend = os.environ.get("PARSER_DB_BACKEND")
        try:
            os.environ["PARSER_DB_BACKEND"] = "memory"
            with self.assertRaises(RuntimeError):
                create_listing_repository_from_env()
        finally:
            if previous_backend is None:
                os.environ.pop("PARSER_DB_BACKEND", None)
            else:
                os.environ["PARSER_DB_BACKEND"] = previous_backend

    def test_postgres_backend_requires_dsn(self) -> None:
        previous_backend = os.environ.get("PARSER_DB_BACKEND")
        previous_dsn = os.environ.get("PARSER_POSTGRES_DSN")
        previous_database_url = os.environ.get("DATABASE_URL")
        try:
            os.environ["PARSER_DB_BACKEND"] = "postgres"
            os.environ.pop("PARSER_POSTGRES_DSN", None)
            os.environ.pop("DATABASE_URL", None)

            with self.assertRaises(RuntimeError):
                create_listing_repository_from_env()
        finally:
            if previous_backend is None:
                os.environ.pop("PARSER_DB_BACKEND", None)
            else:
                os.environ["PARSER_DB_BACKEND"] = previous_backend
            if previous_dsn is None:
                os.environ.pop("PARSER_POSTGRES_DSN", None)
            else:
                os.environ["PARSER_POSTGRES_DSN"] = previous_dsn
            if previous_database_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previous_database_url


if __name__ == "__main__":
    unittest.main()
