r"""Conecta a Miko à sua conta Amazon para falar/controlar o Echo (AlexaPy).

Uso (recomendado — login pelo navegador via proxy local em 127.0.0.1):
    .\.venv\Scripts\python.exe scripts\alexa_login.py --email seu@email.com
    .\.venv\Scripts\python.exe scripts\alexa_login.py --email seu@email.com --enable

O script abre a página da Amazon no seu navegador; você digita senha, código
2FA/OTP, captcha ou aprova no celular direto na página. A senha NÃO é salva; o
AlexaPy grava apenas o cookie de sessão em data/alexa (fora do git).

Modo legado (tenta preencher o login pelo terminal, pode falhar se a Amazon
mudar a página):
    .\.venv\Scripts\python.exe scripts\alexa_login.py --direct --email seu@email.com
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import inspect
import logging
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR, Settings

log = logging.getLogger("miko.alexa_login")


def _save_captcha(login, base: Path, image_url: str) -> None:
    if not image_url:
        return
    try:
        import httpx

        url = image_url
        if not url.startswith("http"):
            url = urljoin(f"https://www.{login.url}/", url)
        cookies = (
            login._get_cookies_from_session()
            if hasattr(login, "_get_cookies_from_session")
            else {}
        )
        headers = getattr(login, "_headers", {}) or {}
        with httpx.Client(follow_redirects=True, timeout=15) as client:
            response = client.get(
                url,
                headers={
                    str(k): str(v)
                    for k, v in headers.items()
                    if k.lower() != "host"
                },
                cookies={str(k): str(v) for k, v in cookies.items()},
            )
        if response.status_code == 200 and response.content:
            target = base / "captcha.png"
            target.write_bytes(response.content)
            print(f"Imagem do captcha salva em: {target}")
    except Exception as exc:  # noqa: BLE001 - captcha é ajuda opcional
        print(f"(não consegui baixar o captcha automaticamente: {exc})")
    print(f"URL do captcha: {image_url}")


async def _close_login(login) -> None:
    if login is None:
        return
    try:
        result = login.close()
        if inspect.isawaitable(result):
            await result
    except Exception as exc:  # noqa: BLE001 - fechamento é limpeza
        print(f"Aviso ao fechar a sessão: {exc}")


async def _direct_login(login, args: argparse.Namespace, base: Path) -> bool:
    """Modo legado: tenta o login por formulário no terminal."""
    existing = await login.load_cookie()
    if existing:
        print("Cookie existente encontrado; tentando reutilizar a sessão...")
    data: dict[str, str] = {}
    for _attempt in range(12):
        await login.login(data=data or None)
        status = login.status or {}
        if status.get("login_successful"):
            return True
        if (
            status.get("error_message")
            or status.get("login_failed")
            or status.get("ap_error")
        ):
            detail = (
                status.get("error_message")
                or status.get("login_failed")
                or status.get("message")
                or status
            )
            print(f"Não consegui entrar na conta Amazon: {detail}")
            return False
        if status.get("captcha_required"):
            image_url = str(status.get("captcha_image_url") or "")
            _save_captcha(login, base, image_url)
            data["captcha"] = input("Código do captcha: ").strip()
            continue
        if status.get("authselect_required"):
            print(
                status.get("authselect_message")
                or "Escolha o método de verificação:"
            )
            data["authselectoption"] = input("Opção (número): ").strip()
            continue
        if status.get("securitycode_required"):
            if args.otp_secret:
                print("Usando código TOTP do --otp-secret...")
                continue
            code = input("Código 2FA/OTP enviado pela Amazon: ").strip()
            if not code:
                print("Código vazio.")
                return False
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
        print(
            "O login direto pelo terminal falhou nessa etapa. "
            "Rode sem --direct para usar o login pelo navegador (recomendado)."
        )
        return False
    print("Não consegui concluir o login direto na Amazon.")
    return False


async def connect(args: argparse.Namespace) -> int:
    try:
        from alexapy import AlexaAPI, AlexaLogin

        try:
            from alexapy import AlexaProxy
        except Exception:  # noqa: BLE001 - versões antigas podem não ter
            AlexaProxy = None
    except Exception as exc:  # noqa: BLE001 - dependência opcional
        print("AlexaPy não está instalado. Rode: pip install -r requirements-alexa.txt")
        print(f"Detalhe: {exc}")
        return 2

    if getattr(args, "debug", False):
        logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(name)s: %(message)s")

    email = (args.email or input("E-mail da conta Amazon: ")).strip()
    if not email:
        print("E-mail vazio.")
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

    direct = bool(getattr(args, "direct", False))
    password = ""
    if direct:
        password = getpass.getpass("Senha da Amazon (não será salva): ")
        if not password:
            print("Senha vazia.")
            return 2

    def make_login():
        return AlexaLogin(
            url=url,
            email=email,
            password=password,
            outputpath=outputpath,
            otp_secret=args.otp_secret or "",
            debug=bool(getattr(args, "debug", False)),
        )

    login = make_login()

    async def browser_login() -> bool:
        nonlocal login
        if AlexaProxy is None:
            print(
                "AlexaPy instalado não tem o AlexaProxy (login pelo navegador). "
                "Atualize: pip install -U -r requirements-alexa.txt"
            )
            return False
        existing: dict = {}
        try:
            existing = await login.load_cookie()
        except Exception:  # noqa: BLE001 - cookie quebrado cai no navegador
            existing = {}
        if existing:
            print("Cookie existente encontrado; tentando reaproveitar a sessão...")
            try:
                valid = await login.test_loggedin()
                if valid and (login.status or {}).get("login_successful"):
                    print("Sessão existente válida; reutilizando.")
                    return True
            except Exception as exc:  # noqa: BLE001 - cookie expirado
                print(f"Cookie existente não valeu ({exc}); abrindo login no navegador...")
            await _close_login(login)
            login = make_login()

        class BrowserProxy(AlexaProxy):
            def __init__(self, login_obj, base_url):
                super().__init__(login_obj, base_url)
                self.finished = asyncio.Event()

            async def test_amazon_url(self, resp, data, query):
                result = await super().test_amazon_url(resp, data, query)
                if result:
                    self.finished.set()
                return result

        proxy = BrowserProxy(login, "http://127.0.0.1")
        try:
            try:
                import httpx

                timeout = httpx.Timeout(
                    connect=30.0, read=120.0, write=30.0, pool=30.0
                )
                if getattr(proxy, "session", None) is not None:
                    proxy.session.timeout = timeout
            except Exception as exc:  # noqa: BLE001 - timeout é ajuste opcional
                log.debug("Não consegui ajustar timeout do proxy: %s", exc)
            await proxy.start_proxy(host="127.0.0.1")
            access = str(proxy.access_url())
            print(
                "\nAbra esta página no navegador e faça login na sua conta Amazon:\n"
                f"  {access}\n"
                "Digite senha, código 2FA/OTP, captcha ou aprove no celular direto "
                "na página da Amazon.\n"
                "Se aparecer erro de passkey, escolha “usar senha” ou “receber "
                "código”.\n"
                "O proxy fica só em 127.0.0.1 e será encerrado após o login "
                "(Ctrl+C para cancelar).\n"
            )
            try:
                opened = webbrowser.open(access)
                if not opened:
                    print(
                        "Não consegui abrir o navegador automaticamente; "
                        "copie a URL acima."
                    )
            except Exception:  # noqa: BLE001 - navegador opcional
                print(
                    "Não consegui abrir o navegador automaticamente; "
                    "copie a URL acima."
                )
            try:
                await asyncio.wait_for(
                    proxy.finished.wait(),
                    timeout=float(getattr(args, "timeout", 300.0)),
                )
            except TimeoutError:
                print(
                    f"\nTempo esgotado ({int(getattr(args, 'timeout', 300.0))} s) "
                    "aguardando o login no navegador."
                )
                return False
        finally:
            try:
                await proxy.stop_proxy()
            except Exception as exc:  # noqa: BLE001 - limpeza
                print(f"Aviso ao fechar o proxy: {exc}")

        print("Login recebido; validando sessão...")
        valid = False
        try:
            valid = bool(await login.test_loggedin())
        except Exception as exc:  # noqa: BLE001 - validação
            print(f"Falha ao validar a sessão após o navegador: {exc}")
        if not valid:
            try:
                await login.login()
                valid = bool((login.status or {}).get("login_successful"))
            except Exception as exc:  # noqa: BLE001 - fallback de finalização
                print(f"Falha ao finalizar o login: {exc}")
        if not valid:
            print(
                "Não consegui validar o login. Verifique se a página mostrou "
                "sucesso; se a Amazon exigir passkey, use outra forma de "
                "verificação (senha/código) ou rode com --debug."
            )
            return False
        try:
            await login.finalize_login()
        except Exception as exc:  # noqa: BLE001 - finalização
            print(f"Aviso ao finalizar login: {exc}")
        try:
            await login.save_cookiefile()
        except Exception as exc:  # noqa: BLE001 - o login já tenta salvar
            print(f"Aviso ao salvar cookie: {exc}")
        return True

    async def finish() -> int:
        status = login.status or {}
        if not status.get("login_successful"):
            print("Não consegui concluir o login na Amazon.")
            return 2
        try:
            raw_devices = await AlexaAPI.get_devices(login) or []
        except Exception as exc:  # noqa: BLE001 - lista é melhor esforço
            print(f"Aviso: não consegui listar os Echoes agora ({exc}).")
            raw_devices = []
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
                selected = str(
                    item.get("serialNumber") or item.get("deviceSerialNumber") or ""
                )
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
                        matched.get("serialNumber")
                        or matched.get("deviceSerialNumber")
                        or ""
                    )
                else:
                    print(
                        f"Aviso: dispositivo “{selected}” não está na lista; "
                        "salvando como está (confira em Casa → Echo/Alexa)."
                    )
        elif len(devices) == 1:
            selected = str(
                devices[0].get("serialNumber")
                or devices[0].get("deviceSerialNumber")
                or ""
            )
            print(f"Usando o único dispositivo encontrado como padrão: {selected}")
        elif devices:
            answer = input(
                "Número do Echo padrão (Enter = anunciar em todos os Echoes): "
            ).strip()
            if answer.isdigit() and 1 <= int(answer) <= len(devices):
                item = devices[int(answer) - 1]
                selected = str(
                    item.get("serialNumber") or item.get("deviceSerialNumber") or ""
                )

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

    try:
        if direct:
            ok = await _direct_login(login, args, base)
        else:
            ok = await browser_login()
        if not ok:
            return 2
        # Salva a conta/cookie no settings.json antes de listar/escolher o
        # dispositivo: se o usuário interromper a escolha, a Miko já reconhece
        # o e-mail e o cookie na próxima atualização.
        try:
            early = Settings.load()
            early.save_alexa(
                enabled=True if args.enable else None,
                provider="alexapy",
                email=email,
                amazon_url=url,
            )
        except Exception as exc:  # noqa: BLE001 - o salvamento final tenta de novo
            print(f"Aviso ao salvar configuração inicial: {exc}")
        return await finish()
    finally:
        await _close_login(login)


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
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Modo legado: tentar login por formulário no terminal (pode falhar)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Segundos aguardando o login no navegador (padrão: 300)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Mostra logs detalhados do AlexaPy (pode incluir dados técnicos)",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(connect(args)))


if __name__ == "__main__":
    main()
