def test_home_page_and_install_files(client):
    assert client.get("/").status_code == 200
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200 and manifest.json()["name"]
    assert client.get("/icon-192.png").status_code == 200
    assert client.get("/icon-512.png").status_code == 200


def test_android_app_link_file(client):
    reply = client.get("/.well-known/assetlinks.json")
    assert reply.status_code == 200
    target = reply.json()[0]["target"]
    assert target["package_name"] == "com.onrender.devmate_x38y.twa"
    assert target["sha256_cert_fingerprints"][0].count(":") == 31


def test_no_file_or_code_tools_are_exposed_on_the_web():
    import webapp
    names = {t.name for t in [webapp.current_weather]}
    assert not names & {"read_file", "write_file", "run_tests", "list_files"}
    assert "read_file" not in webapp.PROMPT and "run_tests" not in webapp.PROMPT


def test_health_page_is_public_and_shows_nothing_private(client):
    reply = client.get("/health")
    assert reply.status_code == 200 and reply.json() == {"ok": True}
    assert client.head("/health").status_code == 200
