"""Create local environment configuration without replacing existing credentials."""
from pathlib import Path
import secrets


def main():
    directory = Path(__file__).resolve().parents[1]
    values = {
        "POSTGRES_PASSWORD": secrets.token_hex(20),
        "APP_DB_PASSWORD": secrets.token_hex(20),
        "FLASK_SECRET_KEY": secrets.token_hex(32),
        "MAINTAINER_USER": "maintainer",
        "MAINTAINER_PASSWORD": secrets.token_hex(8),
        "WEB_PORT": 8080,
        "COOKIE_SECURE": 0,
    }
    path = directory / ".env"
    try:
        with path.open("x") as handle:
            path.chmod(0o600)
            handle.writelines(f"{key}={value}\n" for key, value in values.items())
    except FileExistsError:
        print(".env 已存在，继续使用当前配置。")
    else:
        print("已创建 .env。登录用户名与初始密码见 MAINTAINER_USER 和 MAINTAINER_PASSWORD。")


if __name__ == "__main__":
    main()
