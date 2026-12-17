"""Avisos de precio a tu medida: «avísame si Indra baja de 200 €» o «si Santander sube de 14 €».

Se comprueban de dos formas:
- en la app, cada vez que la abres (con las velas diarias desde que creaste el aviso);
- por Telegram, cada hora en horario de mercado (scripts/alertas.py), solo cuando el precio CRUZA el nivel, una
  vez por cruce. Así no recibes el mismo aviso una y otra vez mientras el precio sigue al otro lado.
"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

TIPOS = {"baja": "baja de", "sube": "sube de"}
# Aviso que la app crea sola para una posición «sin stop-loss, solo vigilar»: va con la posición y, si ya no la
# tienes (la vendiste o importaste otra cartera), deja de tener sentido.
NOTA_ALARMA = "Nivel de alarma de tu posición sin stop-loss"


def huerfana(a: dict, posiciones: dict) -> bool:
    """El aviso es la alarma de una posición que ya no tienes."""
    return a.get("nota") == NOTA_ALARMA and a.get("ticker") not in posiciones


def quitar_huerfanas(cuenta: dict) -> bool:
    """Borra de la cuenta las alarmas de posiciones que ya no tiene. Devuelve si ha quitado alguna."""
    if "posiciones" not in cuenta:
        return False
    antes = cuenta.get("alertas", [])
    quedan = [a for a in antes if not huerfana(a, cuenta["posiciones"])]
    if len(quedan) == len(antes):
        return False
    cuenta["alertas"] = quedan
    return True


def nueva(lista: list[dict], ticker: str, nombre: str, tipo: str, precio: float, precio_actual: float | None,
          nota: str = "", hoy: date | None = None) -> str | None:
    """Añade un aviso. Devuelve un mensaje de error o None si se ha creado."""
    if tipo not in TIPOS:
        return "Tipo de aviso no válido."
    if not precio or precio <= 0:
        return "Pon un precio mayor que cero."
    if precio_actual:
        if tipo == "baja" and precio_actual <= precio:
            return (f"{nombre} ya está por debajo de ese precio ({_num(precio_actual)}). Pon un nivel más bajo o un "
                    "aviso de subida.")
        if tipo == "sube" and precio_actual >= precio:
            return (f"{nombre} ya está por encima de ese precio ({_num(precio_actual)}). Pon un nivel más alto o "
                    "un aviso de bajada.")
    lista.append({"id": max((a["id"] for a in lista), default=0) + 1, "ticker": ticker, "nombre": nombre,
                  "tipo": tipo, "precio": float(precio), "nota": nota.strip(),
                  "creada": (hoy or date.today()).isoformat(), "creada_hora": None if hoy else _ahora_madrid(),
                  "disparada": None, "precio_disparo": None})
    return None


def _ahora_madrid() -> str:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y-%m-%dT%H:%M")


def cumple(tipo: str, nivel: float, minimo: float, maximo: float) -> bool:
    return minimo <= nivel if tipo == "baja" else maximo >= nivel


def revisar(lista: list[dict], historicos: dict[str, pd.DataFrame]) -> list[dict]:
    """Marca como disparados los avisos activos cuyo nivel se ha tocado después del día en que se crearon (o al
    cierre de ese mismo día). Devuelve los que se acaban de disparar."""
    nuevos = []
    for a in lista:
        if a.get("disparada"):
            continue
        df = historicos.get(a["ticker"])
        if df is None or df.empty:
            continue
        creada = pd.Timestamp(a["creada"])
        idx = pd.to_datetime(df.index).normalize()
        despues = df[idx > creada]
        mismo_dia = df[idx == creada]
        for dia, f in despues.iterrows():
            if cumple(a["tipo"], a["precio"], float(f["Low"]), float(f["High"])):
                a["disparada"], a["precio_disparo"] = pd.Timestamp(dia).date().isoformat(), float(f["Close"])
                break
        if not a.get("disparada") and despues.empty and not mismo_dia.empty:
            cierre = float(mismo_dia["Close"].iloc[-1])
            if cumple(a["tipo"], a["precio"], cierre, cierre):
                a["disparada"], a["precio_disparo"] = a["creada"], cierre
        if a.get("disparada"):
            nuevos.append(a)
    return nuevos


def cruces_en_ventana(lista: list[dict], intradia: dict[str, pd.DataFrame], desde: datetime,
                      hasta: datetime) -> list[dict]:
    """Avisos activos cuyo nivel se ha CRUZADO entre `desde` y `hasta` (velas intradía en hora de Madrid, sin
    zona horaria): antes de `desde` el precio estaba al otro lado y dentro de la ventana lo ha tocado."""
    cruzados = []
    for a in lista:
        if a.get("disparada"):
            continue
        df = intradia.get(a["ticker"])
        if df is None or df.empty:
            continue
        antes = df[df.index < desde]
        ventana = df[(df.index >= desde) & (df.index < hasta)]
        if antes.empty or ventana.empty:
            continue
        previo = float(antes["Close"].iloc[-1])
        if cumple(a["tipo"], a["precio"], previo, previo):
            continue   # ya estaba al otro lado: no es un cruce nuevo
        if cumple(a["tipo"], a["precio"], float(ventana["Low"].min()), float(ventana["High"].max())):
            cruzados.append({**a, "precio_ahora": float(ventana["Close"].iloc[-1])})
    return cruzados


def ultimo_cruce(a: dict, df: pd.DataFrame) -> tuple[pd.Timestamp, float] | None:
    """Momento (vela intradía) en que el precio cruzó por última vez el nivel del aviso desde que se creó, y el
    precio de ahora. None si no lo ha cruzado."""
    if df is None or df.empty:
        return None
    # Desde el momento en que creaste el aviso (no desde las 00:00 de ese día): un movimiento de antes no cuenta.
    df = df[df.index >= pd.Timestamp(a.get("creada_hora") or a["creada"])]
    if df.empty:
        return None
    # Si ya estaba al otro lado en la primera vela (avisos antiguos sin hora), no es un cruce nuevo.
    primero = float(df["Close"].iloc[0])
    cruce, al_otro_lado = None, cumple(a["tipo"], a["precio"], primero, primero)
    for ts, f in df.iterrows():
        toca = cumple(a["tipo"], a["precio"], float(f["Low"]), float(f["High"]))
        if toca and not al_otro_lado:
            cruce = ts
        al_otro_lado = cumple(a["tipo"], a["precio"], float(f["Close"]), float(f["Close"]))
    return (cruce, float(df["Close"].iloc[-1])) if cruce is not None else None


def cruces_nuevos(lista: list[dict], intradia: dict[str, pd.DataFrame], avisados: dict[str, str], cuenta: str,
                  ahora: datetime, horas: int = 26) -> list[dict]:
    """Avisos activos con un cruce que aún no se ha mandado por Telegram (`avisados`: aviso -> momento del último
    cruce ya avisado, se actualiza). No depende de a qué hora se ejecute el aviso: si GitHub va con retraso o
    Yahoo publica tarde, el cruce se avisa en la siguiente vuelta, y nunca dos veces."""
    salida = []
    for a in lista:
        if a.get("disparada"):
            continue
        r = ultimo_cruce(a, intradia.get(a["ticker"]))
        if not r:
            continue
        cruce, precio = r
        clave = f"{cuenta}|{a['id']}|{a['creada']}"
        if avisados.get(clave) == cruce.isoformat() or cruce < pd.Timestamp(ahora) - pd.Timedelta(hours=horas):
            continue
        avisados[clave] = cruce.isoformat()
        salida.append({**a, "precio_ahora": precio})
    return salida


def _num(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def texto(a: dict, precio_ahora: float | None = None) -> str:
    verbo = "ha bajado de" if a["tipo"] == "baja" else "ha subido de"
    s = f"{a['nombre']} {verbo} {_num(a['precio'])}"
    if precio_ahora:
        s += f" (ahora {_num(precio_ahora)})"
    return s + (f". Tu nota: «{a['nota']}»" if a.get("nota") else "")


def describir(a: dict) -> str:
    return f"Avísame si {a['nombre']} {TIPOS[a['tipo']]} {_num(a['precio'])}"


__all__ = ["TIPOS", "NOTA_ALARMA", "huerfana", "quitar_huerfanas", "nueva", "cumple", "revisar", "cruces_en_ventana", "ultimo_cruce", "cruces_nuevos", "texto",
           "describir"]
