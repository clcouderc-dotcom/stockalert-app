from datetime import datetime, timezone
import os
import requests
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def enviar_telegram(mensaje: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Aviso: faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en .env")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje},
            timeout=15,
        )
        if not resp.ok:
            print(f"Error enviando a Telegram: {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"Excepción al enviar a Telegram: {e}")


def formatear_symbol(ticker: str, mercado: str) -> str:
    t = (ticker or "").strip().upper()
    m = (mercado or "").strip().upper()
    if m in ("CL", "CHILE", "BCS", "SANTIAGO") and not t.endswith(".SN"):
        return f"{t}.SN"
    return t


def obtener_precio_actual(symbol: str) -> float | None:
    try:
        ticker_obj = yf.Ticker(symbol)
        info = ticker_obj.fast_info
        precio = info.get("lastPrice") or info.get("regularMarketPrice")
        if precio is None:
            hist = ticker_obj.history(period="5d")
            if not hist.empty:
                precio = float(hist["Close"].dropna().iloc[-1])
        return round(float(precio), 4) if precio is not None else None
    except Exception as e:
        print(f"Error consultando {symbol} en yfinance: {e}")
        return None


def obtener_posiciones() -> list[dict]:
    url = f"{SUPABASE_URL}/rest/v1/posiciones?select=*"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
    }
    resp = requests.get(url, headers=headers, timeout=20)
    resp.raise_for_status()
    return resp.json()


def actualizar_posicion(row_id: str, payload: dict) -> None:
    url = f"{SUPABASE_URL}/rest/v1/posiciones?id=eq.{row_id}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    resp = requests.patch(url, headers=headers, json=payload, timeout=20)
    resp.raise_for_status()


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("Error: faltan SUPABASE_URL o SUPABASE_KEY en .env")
        return

    posiciones = obtener_posiciones()
    if not posiciones:
        print("No se encontraron filas en 'posiciones'.")
        return

    ahora_iso = datetime.now(timezone.utc).isoformat()

    for pos in posiciones:
        row_id = pos.get("id")
        ticker = pos.get("ticker", "")
        mercado = pos.get("mercado", "US")
        cantidad = pos.get("cantidad")
        precio_compra = pos.get("precio_compra")
        take_profit = pos.get("take_profit")
        stop_loss = pos.get("stop_loss")
        alerta_tp_enviada = bool(pos.get("alerta_tp_enviada", False))
        alerta_sl_enviada = bool(pos.get("alerta_sl_enviada", False))

        symbol = formatear_symbol(ticker, mercado)
        precio_actual = obtener_precio_actual(symbol)

        if precio_actual is None:
            print(f"[{ticker} ({symbol})] No se pudo obtener precio actual.")
            continue

        payload = {
            "precio_actual": precio_actual,
            "actualizado_en": ahora_iso,
        }
        mensajes_alerta = []

        # Revisar Take Profit
        if take_profit is not None:
            tp_val = float(take_profit)
            if precio_actual >= tp_val and not alerta_tp_enviada:
                payload["alerta_tp_enviada"] = True
                mensajes_alerta.append(
                    f"🎯 Take Profit alcanzado en {ticker} ({mercado}): actual {precio_actual} >= TP {tp_val}"
                )
            elif precio_actual < tp_val and alerta_tp_enviada:
                payload["alerta_tp_enviada"] = False

        # Revisar Stop Loss
        if stop_loss is not None:
            sl_val = float(stop_loss)
            if precio_actual <= sl_val and not alerta_sl_enviada:
                payload["alerta_sl_enviada"] = True
                mensajes_alerta.append(
                    f"🛑 Stop Loss activado en {ticker} ({mercado}): actual {precio_actual} <= SL {sl_val}"
                )
            elif precio_actual > sl_val and alerta_sl_enviada:
                payload["alerta_sl_enviada"] = False

        actualizar_posicion(row_id, payload)
        print(
            f"Actualizado {ticker} ({symbol}) | precio_actual={precio_actual} | "
            f"compra={precio_compra} | cant={cantidad}"
        )

        for msg in mensajes_alerta:
            enviar_telegram(msg)


if __name__ == "__main__":
    main()