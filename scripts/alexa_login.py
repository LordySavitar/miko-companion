r"""Conecta a Miko à sua conta Amazon para falar/controlar o Echo (AlexaPy).

Uso:
    .\.venv\Scripts\python.exe scripts\alexa_login.py --email seu@email.com
    .\.venv\Scripts\python.exe scripts\alexa_login.py --email seu@email.com --enable

A senha é pedida no terminal e NÃO é salva. O AlexaPy grava apenas o cookie de
sessão em data/alexa (fora do git). O login usa a API não oficial da Alexa pela
internet; o caminho local via Matter fica reservado como opção futura.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import inspect
import sys
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR, Settings


def _save_captcha(login, base: Path, image_url: str) -> None:
    if not image_url:
        return
    try:
        import httpx

        url = image_url
        if not url.startswith("http"):
            url = urljoin(f"https://www.{login.url}/", url)
        cookies = login._get_cookies_from_session() if hasattr(login, "_get_cookies_from_session") else {}
        headers = getattr(login, "_headers", {}) or {}
        with httpx.Client(follow_redirects=True, timeout=15) as client:
            response = client.get(
                url,
                headers={str(k): str(v) for k, v in headers.items() if k.lower() != "host"},
                cookies={str(k): str(v) for k, v in cookies.items()},
            )
        if response.status_code == 200 and response.content:
            target = base / "captcha.png"
            target.write_bytes(response.content)
            print(f"Imagem do captcha salva em: {target}")
    except Exception as exc:  # noqa: BLE001 - captcha é ajuda opcional
        print(f"(não consegui baixar o captcha automaticamente: {exc})")
    print(f"URL do captcha: {image_url}")


async def connect(args: argparse.Namespace) -> int:
    try:
        from alexapy import AlexaAPI, AlexaLogin
    except Exception as exc:  # noqa: BLE001 - dependência opcional
        print("AlexaPy não está instalado. Rode: pip install -r requirements-alexa.txt")
        print(f"Detalhe: {exc}")
        return 2

    email = (args.email or input("E-mail da conta Amazon: ")).strip()
    if not email:
        print("E-mail vazio.")
        return 2
    password = getpass.getpass("Senha da Amazon (não será salva): ")
    if not password:
        print("Senha vazia.")
        return 2
    url = (args.url or "amazon.com.br").strip().lower()
    url = url.removeprefix("https://").removeprefix("http://").rstrip("/")
    if not url:
        url = "amazon.com.br"

    base = DATA_DIR / "alexa"
    (base / ".storage").mkdir(parents=True, exist_ok=True)

    def outputpath(relative: str) -> str:
        target = base / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        return str(target)

    login = AlexaLogin(
        url=url,
        email=email,
        password=password,
        outputpath=outputpath,
        otp_secret=args.otp_secret or "",
    )
    try:
        existing = await login.load_cookie()
        if existing:
            print("Cookie existente encontrado; tentando reutilizar a sessão...")
        data: dict[str, str] = {}
        for _attempt in range(12):
            await login.login(data=data or None)
            status = login.status or {}
            if status.get("login_successful"):
                break
            if status.get("error_message") or status.get("login_failed") or status.get("ap_error"):
                detail = (
                    status.get("error_message")
                    or status.get("login_failed")
                    or status.get("message")
                    or status
                )
                print(f"Não consegui entrar na conta Amazon: {detail}")
                return 2
            if status.get("captcha_required"):
                image_url = str(status.get("captcha_image_url") or "")
                _save_captcha(login, base, image_url)
                data["captcha"] = input("Código do captcha: ").strip()
                continue
            if status.get("authselect_required"):
                print(status.get("authselect_message") or "Escolha o método de verificação:")
                data["authselectoption"] = input("Opção (número): ").strip()
                continue
            if status.get("securitycode_required"):
                if args.otp_secret:
                    print("Usando código TOTP do --otp-secret...")
                    continue
                code = input("Código 2FA/OTP enviado pela Amazon: ").strip()
                if not code:
                    print("Código vazio.")
                    return 2
                data["securitycode"] = code
                continue
            if status.get("claimspicker_required"):
                print(status.get("claimspicker_message") or "Escolha uma opção:")
                data["claimsoption"] = input("Opção (número): ").strip()
                continue
            if status.get("verificationcode_required"):
                data["verificationcode"] = input("Código de verificação: ").strip()
                continue
            print("A Amazon pediu uma etapa não reconhecida:", status)
            if status.get("message"):
                print(status.get("message"))
            return 2
        status = login.status or {}
        if not status.get("login_successful"):
            print("Não consegui concluir o login na Amazon.")
            return 2

        try:
            await login.save_cookiefile()
        except Exception as exc:  # noqa: BLE001 - o login já tentou salvar
            print(f"Aviso ao salvar cookie: {exc}")

        raw_devices = await AlexaAPI.get_devices(login) or []
        devices = [
            item
            for item in raw_devices
            if isinstance(item, dict)
            and (item.get("serialNumber") or item.get("deviceSerialNumber"))
        ]
        print("\nDispositivos encontrados na conta:")
        for index, item in enumerate(devices, 1):
            serial = item.get("serialNumber") or item.get("deviceSerialNumber")
            name = item.get("name") or item.get("accountName") or serial
            family = item.get("deviceFamily") or ""
            print(f"  {index}. {name} — {serial} [{family}]")

        selected = (args.device or "").strip()
        if selected:
            if selected.isdigit() and 1 <= int(selected) <= len(devices):
                item = devices[int(selected) - 1]
                selected = str(item.get("serialNumber") or item.get("deviceSerialNumber") or "")
            else:
                matched = None
                for item in devices:
                    candidates = [
                        item.get("serialNumber"),
                        item.get("deviceSerialNumber"),
                        item.get("name"),
                        item.get("accountName"),
                    ]
                    if any(
                        selected.casefold() == str(value).casefold()
                        for value in candidates
                        if value
                    ):
                        matched = item
                        break
                if matched:
                    selected = str(
                        matched.get("serialNumber") or matched.get("deviceSerialNumber") or ""
                    )
                else:
                    print(
                        f"Aviso: dispositivo “{selected}” não está na lista; "
                        "salvando como está (confira em Casa → Echo/Alexa)."
                    )
        elif len(devices) == 1:
            selected = str(devices[0].get("serialNumber") or devices[0].get("deviceSerialNumber") or "")
            print(f"Usando o único dispositivo encontrado como padrão: {selected}")
        elif devices:
            answer = input(
                "Número do Echo padrão (Enter = anunciar em todos os Echoes): "
            ).strip()
            if answer.isdigit() and 1 <= int(answer) <= len(devices):
                item = devices[int(answer) - 1]
                selected = str(item.get("serialNumber") or item.get("deviceSerialNumber") or "")

        settings = Settings.load()
        settings.save_alexa(
            enabled=True if args.enable else None,
            provider="alexapy",
            email=email,
            amazon_url=url,
            default_device=selected,
        )
        print("\nSessão salva em data/alexa (somente cookie; senha não foi salva).")
        if selected:
            print(f"Dispositivo padrão salvo: {selected}")
        if args.enable or settings.alexa.enabled:
            print("Integração Echo/Alexa ativada. Teste em Casa → Echo/Alexa.")
        else:
            print("Agora ative o switch em Casa → Echo/Alexa para começar a usar.")
        return 0
    finally:
        try:
            result = login.close()
            if inspect.isawaitable(result):
                await result
        except Exception as exc:  # noqa: BLE001 - fechamento é limpeza
            print(f"Aviso ao fechar a sessão: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", default="", help="E-mail da conta Amazon")
    parser.add_argument(
        "--url", default="amazon.com.br", help="Domínio Amazon (padrão: amazon.com.br)"
    )
    parser.add_argument(
        "--otp-secret", default="", help="Segredo TOTP opcional (não é salvo)"
    )
    parser.add_argument(
        "--device",
        default="",
        help="Serial, nome ou número do Echo padrão (vazio = escolher no final)",
    )
    parser.add_argument(
        "--enable", action="store_true", help="Já ativar a integração após conectar"
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(connect(args)))


if __name__ == "__main__":
    main()
