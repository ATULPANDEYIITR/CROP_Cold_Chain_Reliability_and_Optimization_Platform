from src.crop_platform.api import create_app
from src.crop_platform.config import Settings


def test_application_factory_exposes_service_metadata(tmp_path):
    app = create_app(
        Settings(
            database_path=tmp_path / "application-test.db",
            environment="test",
        )
    )

    assert app.title == "CROP Cold Chain Operations API"
    assert app.version == "1.0.0"
    assert app.openapi_url == "/api/openapi.json"
    assert app.docs_url is None
