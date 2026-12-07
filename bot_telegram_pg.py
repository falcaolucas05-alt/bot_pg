import io
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
import pandas as pd
import telebot

TOKEN = "9213044179:AAFLDGErSC2HFB77rxavj0YtFmC6469k2vg"
bot = telebot.TeleBot(TOKEN)

PASTA_ATUAL = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_BASE = os.path.join(PASTA_ATUAL, "base_pgs.xlsx")

_cache_df = None
_ultima_modificacao = 0

def obter_base():
    global _cache_df, _ultima_modificacao
    if not os.path.exists(ARQUIVO_BASE):
        return pd.DataFrame(columns=["PG", "LATITUDE", "LONGITUDE"])

    mod_time = os.path.getmtime(ARQUIVO_BASE)
    if _cache_df is None or mod_time != _ultima_modificacao:
        df = pd.read_excel(ARQUIVO_BASE)
        df["PG"] = df["PG"].astype(str).str.strip().str.upper()
        _cache_df = df.set_index("PG", drop=False)
        _ultima_modificacao = mod_time
        print(f"[Base atualizada] {len(_cache_df)} PGs carregados.")
    return _cache_df

def gerar_kml(registros):
    placemarks = []
    for item in registros:
        placemarks.append(f"""
        <Placemark>
            <name>{item['PG']}</name>
            <description>Lat: {item['LATITUDE']} | Lon: {item['LONGITUDE']}</description>
            <Point>
                <coordinates>{item['LONGITUDE']},{item['LATITUDE']},0</coordinates>
            </Point>
        </Placemark>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.com/kml/2.2">
  <Document>
    <name>PGs Localizados - Equatorial</name>
    {''.join(placemarks)}
  </Document>
</kml>"""

@bot.message_handler(commands=["start", "help"])
def boas_vindas(message):
    df = obter_base()
    texto = (
        f"⚡ *Consulta de PGs Ativa*\n"
        f"Base carregada com *{len(df)}* PGs.\n\n"
        "Envie um ou vários códigos de PG (ex: `C252255` ou uma lista separada por espaço/linha) "
        "para receber a localização no Google Maps, o pino no Telegram e o arquivo `.kml`."
    )
    bot.reply_to(message, texto, parse_mode="Markdown")

@bot.message_handler(func=lambda m: True)
def consultar_pgs(message):
    df = obter_base()
    if df.empty:
        bot.reply_to(message, "⚠️ Arquivo `base_pgs.xlsx` não encontrado.", parse_mode="Markdown")
        return

    tokens = re.findall(r"\b(?:C\d{6}|\d{8})\b", message.text.upper())
    codigos = list(dict.fromkeys(tokens))

    if not codigos:
        bot.reply_to(
            message,
            "Não identifiquei nenhum código de PG válido.\nEnvie no formato `CXXXXXX` (ex: `C252255`) ou 8 dígitos.",
            parse_mode="Markdown"
        )
        return

    encontrados = []
    nao_encontrados = []

    for pg in codigos:
        if pg in df.index:
            linha = df.loc[pg]
            if isinstance(linha, pd.DataFrame):
                linha = linha.iloc[0]
            encontrados.append({
                "PG": pg,
                "LATITUDE": float(linha["LATITUDE"]),
                "LONGITUDE": float(linha["LONGITUDE"])
            })
        else:
            nao_encontrados.append(pg)

    if len(encontrados) == 1:
        item = encontrados[0]
        lat, lon = item["LATITUDE"], item["LONGITUDE"]
        link_maps = f"https://www.google.com/maps?q={lat},{lon}"
        msg = (
            f"📍 *PG {item['PG']}*\n"
            f"Lat: `{lat}` | Lon: `{lon}`\n"
            f"🗺️ [Abrir no Google Maps]({link_maps})"
        )
        bot.reply_to(message, msg, parse_mode="Markdown", disable_web_page_preview=True)
        bot.send_location(message.chat.id, latitude=lat, longitude=lon)

    elif len(encontrados) > 1:
        linhas_msg = [f"✅ *{len(encontrados)} PGs localizados:*\n"]
        for item in encontrados:
            link_maps = f"https://www.google.com/maps?q={item['LATITUDE']},{item['LONGITUDE']}"
            linhas_msg.append(f"• *{item['PG']}*: [Maps]({link_maps}) (`{item['LATITUDE']}, {item['LONGITUDE']}`)")

        bot.reply_to(message, "\n".join(linhas_msg), parse_mode="Markdown", disable_web_page_preview=True)

        kml_bytes = io.BytesIO(gerar_kml(encontrados).encode("utf-8"))
        kml_bytes.name = "PGs_Localizados.kml"
        bot.send_document(message.chat.id, kml_bytes, caption="🌍 Arquivo KML para abrir todos os pontos no Google Earth")

    if nao_encontrados:
        bot.reply_to(
            message,
            f"❌ Não encontrados na base atual ({len(df)} PGs): `{', '.join(nao_encontrados)}`",
            parse_mode="Markdown"
        )

class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot Consulta PG Online")
    def log_message(self, format, *args):
        pass

def iniciar_servidor_web():
    porta = int(os.environ.get("PORT", 8080))
    HTTPServer(("0.0.0.0", porta), HealthCheckHandler).serve_forever()

if __name__ == "__main__":
    threading.Thread(target=iniciar_servidor_web, daemon=True).start()
    obter_base()
    print("Bot @Consulta_PG_bot rodando!")
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=30)
        except Exception as e:
            print(f"Erro ({e}), reconectando em 5s...")
            time.sleep(5)
