r"""Pareia o PC com o Fire TV Stick Lite via ADB local (rede local).

Uso:
    .\.venv\Scripts\python.exe scripts\firetv_pair.py --host 192.168.0.50

No Fire TV, ative Configurações → Meu Fire TV → Opções do desenvolvedor →
Depuração ADB. Ao rodar o script, um aviso aparece na TV: aceite com o controle
remoto. A chave RSA fica em data/firetv/adbkey (fora do git).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR
from app.home.adapters.firetv import FireTVAdapter
from app.home.registry import Device


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="IP local do Fire TV")
    parser.add_argument(
        "--port",
        type=int,
        default=5555,
        help="Porta ADB do Fire TV (padrão: 5555)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=90.0,
        help="Segundos aguardando você aceitar o aviso na TV (padrão: 90)",
    )
    parser.add_argument(
        "--key",
        default=str(DATA_DIR / "firetv" / "adbkey"),
        help="Caminho da chave RSA local (padrão: data/firetv/adbkey)",
    )
    args = parser.parse_args()

    adapter = FireTVAdapter(timeout=8.0, key_path=args.key)
    try:
        mod = adapter._load_adb()
    except Exception as exc:  # noqa: BLE001 - dependência opcional
        print(exc)
        print("Instale com: pip install -r requirements-firetv.txt")
        return 2
    try:
        signer = adapter._ensure_signer(mod)
    except Exception as exc:  # noqa: BLE001 - geração de chave
        print(f"Não consegui gerar/carregar a chave ADB: {exc}")
        return 2
    host = str(args.host).strip().removeprefix("adb://")
    address = host if args.port == 5555 else f"{host}:{args.port}"
    device = Device(
        id="pair",
        name="Fire TV",
        kind="tv",
        adapter="firetv",
        address=address,
    )
    try:
        host, port = adapter._parse_address(device)
    except Exception as exc:  # noqa: BLE001 - validação de endereço
        print(f"Endereço inválido: {exc}")
        return 2

    print(
        "\nAguardando pareamento ADB com o Fire TV...\n"
        "1. No Fire TV: Configurações → Meu Fire TV → Opções do desenvolvedor → "
        "Depuração ADB (ligada).\n"
        "2. Quando aparecer o aviso de depuração na TV, aceite com o controle "
        "remoto (marque “sempre permitir” se aparecer).\n"
        f"Conectando em {host}:{port} por até {int(args.timeout)} s...\n"
    )
    deadline = time.monotonic() + max(5.0, float(args.timeout))
    attempt = 0
    last_error = ""
    while time.monotonic() < deadline:
        attempt += 1
        adb = mod.AdbDevice(mod.TcpTransport(host, port))
        connected = False
        try:
            connected = bool(
                adb.connect(
                    rsa_keys=[signer],
                    transport_timeout_s=5.0,
                    auth_timeout_s=5.0,
                    read_timeout_s=5.0,
                )
            )
            if connected:
                model = str(
                    adb.shell("getprop ro.product.model", timeout_s=5.0) or ""
                ).strip()
                check = str(adb.shell("echo miko-ok", timeout_s=5.0) or "").strip()
                print(
                    f"Pareado com sucesso! Modelo: {model or 'Fire TV'} "
                    f"(resposta: {check or 'ok'})"
                )
                print(
                    "\nAgora na Miko: 🏠 Casa → Adicionar aparelho:\n"
                    "  Nome: Fire TV (ou o que preferir)\n"
                    "  Tipo: TV / Fire TV\n"
                    "  Adaptador: Fire TV (ADB local)\n"
                    f"  Endereço: {host}\n"
                    "  Configuração JSON (opcional para liberar apps): "
                    '{"apps":{"YouTube":"com.amazon.firebat"}}\n'
                )
                return 0
            last_error = "Fire TV ainda não autorizou a chave"
        except Exception as exc:  # noqa: BLE001 - tenta novamente até o timeout
            last_error = str(exc)
        finally:
            if connected:
                try:
                    adb.close()
                except Exception as exc:  # noqa: BLE001 - limpeza
                    print(f"Aviso ao fechar ADB: {exc}")
        if attempt == 1 or attempt % 3 == 0:
            print(f"  tentativa {attempt}: {last_error or 'aguardando aceite na TV'}...")
        time.sleep(2.0)

    print(
        "\nNão deu certo dentro do tempo. Verifique se a Depuração ADB está "
        "ligada no Fire TV, se o PC e a TV estão na mesma Wi-Fi e se o aviso "
        f"foi aceito na TV. Último erro: {last_error or 'sem resposta'}"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
