from pathlib import Path


def test_web_proxy_resolves_recreated_api_container_dynamically() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    nginx_config = (repository_root / "docker" / "nginx.conf").read_text(
        encoding="utf-8"
    )

    assert "resolver 127.0.0.11 ipv6=off valid=10s;" in nginx_config
    assert "set $api_upstream api:8000;" in nginx_config
    assert nginx_config.count("proxy_pass http://$api_upstream;") == 2
    assert "proxy_pass http://api:8000;" not in nginx_config
