"""Funciones inspiradas en otras apps: rentabilidad por periodos, calendario, look-through de fondos, ficha de 5 ejes
y libertad financiera."""

from datetime import date, datetime, timezone

import pandas as pd

from bolsa import eventos, ficha, fondos, libertad, rentabilidad


def test_rentabilidad_por_periodos_con_las_posiciones_de_hoy():
    dias = pd.bdate_range("2024-01-01", "2026-10-16")
    precio = pd.Series(range(len(dias)), index=dias, dtype=float) / 100 + 10
    serie = rentabilidad.valor_diario({"A": 10, "B": 5}, {"A": precio, "B": precio * 2})
    assert serie.iloc[-1] == 10 * precio.iloc[-1] + 5 * precio.iloc[-1] * 2
    periodos = {p["periodo"]: p["pct"] for p in rentabilidad.por_periodos(serie, variacion_hoy=0.5)}
    assert periodos["Hoy"] == 0.5 and periodos["1 año"] > periodos["1 mes"] > 0
    assert "5 años" not in periodos                         # no hay tanta historia


def test_calendario_de_resultados_y_dividendos():
    hoy = date(2026, 10, 16)
    ts = datetime(2026, 10, 28, tzinfo=timezone.utc).timestamp()
    funds = {"SAN.MC": {"earningsTimestamp": ts, "exDividendDate": datetime(2026, 10, 29, tzinfo=timezone.utc)
                        .timestamp()},
             "ITX.MC": {"exDividendDate": datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp()}}   # ya pasó
    lista = eventos.proximos({"SAN.MC": "Santander", "ITX.MC": "Inditex"}, funds, hoy)
    assert [(e["nombre"], e["tipo"], e["dias"]) for e in lista] == [("Santander", "resultados", 12),
                                                                    ("Santander", "ex_dividendo", 13)]
    manana = eventos.proximos({"SAN.MC": "Santander"}, funds, date(2026, 10, 27))
    assert "mañana" in eventos.texto_telegram(manana)


def test_look_through_suma_lo_directo_y_lo_que_llevan_los_fondos():
    comp = {"IWDA.AS": {"top": [{"simbolo": "SAN.MC", "nombre": "Santander", "peso": 0.01},
                                {"simbolo": "AAPL", "nombre": "Apple", "peso": 0.05}],
                        "sectores": {"technology": 0.3}}}
    r = fondos.exposicion({"SAN.MC": 1000}, {"IWDA.AS": 9000}, comp, {"SAN.MC": "Santander", "IWDA.AS": "MSCI World"})
    san = next(e for e in r["empresas"] if e["nombre"] == "Santander")
    assert san["directo"] == 1000 and abs(san["via_fondos"] - 90) < 1e-9 and r["solapes"][0]["nombre"] == "Santander"
    assert r["sectores"] == {"Tecnología": 2700.0} and r["cubierto"] == 1.0


def test_ficha_de_cinco_ejes():
    f = ficha.ficha({"trailingPE": 12, "forwardPE": 10, "priceToBook": 1.0, "targetMeanPrice": 15,
                     "dividendYield": 5, "payoutRatio": 0.5, "fiveYearAvgDividendYield": 4.5}, precio=11)
    assert f["Valoración"]["puntos"] == 6.0 and f["Dividendo"]["puntos"] >= 5
    assert f["Salud"]["puntos"] is None                     # sin datos suficientes: no se inventa
    assert "fuerte en valoración y dividendo" in ficha.resumen(f).lower()


def test_libertad_financiera():
    r = libertad.calcular(2000, 100_000, 1000, 0.04, 0.04)
    assert r["objetivo"] == 600_000 and r["renta_hoy"] == 100_000 * 0.04 / 12
    esc = r["escenarios"]
    assert esc["Optimista"]["anos"] < r["anos"] < esc["Pesimista"]["anos"]
    assert libertad.calcular(1000, 400_000, 0, 0.04)["anos"] == 0


def test_letras_del_tesoro():
    from bolsa import letras

    assert round(letras.precio(2.0, 364), 2) == 980.18           # 1.000 / (1 + 0,02·364/360)
    r = letras.calcular(10_000, 2.0, 364)
    assert r["letras"] == 10 and round(r["intereses"], 2) == 198.21
    assert round(r["impuesto"], 2) == round(r["intereses"] * 0.19, 2)
    assert letras.calcular(500, 2.0, 91)["letras"] == 0


def test_catalogo_grande_sin_grupos_vacios_y_mercados_completo():
    from bolsa import tickers
    from paginas_mercados import GRUPOS_ACCIONES, PESTANAS

    assert all(tickers.CATALOGO.values())
    assert set(GRUPOS_ACCIONES) | (set(PESTANAS) - {"Acciones"}) == set(tickers.CATALOGO)
    assert len(tickers.TODOS_LOS_VALORES) > 450
    assert tickers.nombre_de("TLGO.MC") == "Talgo"


def test_nombre_de_lo_encontrado_con_el_buscador():
    from bolsa import tickers

    assert tickers.nombre_de("QQQ1.XX") == "QQQ1.XX"
    tickers.NOMBRES_BUSCADOS["QQQ1.XX"] = "Algo Raro"
    try:
        assert tickers.nombre_de("QQQ1.XX") == "Algo Raro"
    finally:
        tickers.NOMBRES_BUSCADOS.pop("QQQ1.XX")


def test_cotizaciones_en_bloque_en_trozos_de_150(monkeypatch):
    from yfinance.data import YfData

    from bolsa import datos

    pedidas = []

    def falso(self, url, params=None, timeout=None):
        simbolos = params["symbols"].split(",")
        pedidas.append(len(simbolos))
        return {"quoteResponse": {"result": [
            {"symbol": s, "regularMarketPrice": 110.0, "regularMarketPreviousClose": 100.0,
             "regularMarketChangePercent": 10.0, "regularMarketTime": 1_792_165_352,
             "exchangeTimezoneName": "Europe/Madrid", "fiftyTwoWeekChangePercent": 25.0,
             "twoHundredDayAverage": 90.0, "fiftyTwoWeekHigh": 120.0} for s in simbolos if s != "MAL"]}}

    monkeypatch.setattr(YfData, "get_raw_json", falso)
    monkeypatch.setitem(datos._BLOQUE_EN_PAUSA, "hasta", 0.0)
    tickers = [f"T{i}" for i in range(320)] + ["MAL"]
    r = datos.cotizaciones_bloque(tickers)
    assert sorted(pedidas) == [21, 150, 150] and len(r) == 320 and "MAL" not in r
    q = r["T0"]
    assert q["precio"] == 110 and q["anterior"] == 100 and q["alcista"] and round(q["desde_maximo"], 2) == -8.33
    assert q["var_1a"] == 25 and str(q["fecha"]) == "2026-10-16"
    # precios_recientes usa lo rápido y no descarga nada más si está todo
    assert datos.precios_recientes(["T1", "T2"])["T2"]["variacion_pct"] == 10


def test_catalogo_mundial_por_niveles():
    from bolsa import tickers

    assert len(tickers.TODOS_LOS_VALORES) > 2000
    assert {"Acciones de España", "Acciones de Europa", "Acciones de EEUU",
            "Acciones del resto del mundo"} <= set(tickers.CATEGORIAS)
    assert all(g in tickers.CATALOGO for gs in tickers.CATEGORIAS.values() for g in gs)
    assert tickers.grupo_de("RHM.DE") == "Alemania" and tickers.categoria_de("Alemania") == "Acciones de Europa"
    assert tickers.nombre_de("ITX.MC") == "Inditex"              # el nombre escrito a mano manda
    assert "NVD.DE" not in tickers.CATALOGO["Alemania"]          # Nvidia en Fráncfort no es una empresa alemana
    assert max(len(d) for d in tickers.CATALOGO.values()) <= 200  # listas cortas para el móvil


def test_fondo_desde_importes_del_banco():
    from bolsa import cartera

    n, p = cartera.desde_importes(66_598.66, -2_315.09, 2_443.91)
    assert round(n, 4) == 27.2509 and round(p, 2) == 2528.86
    assert cartera.desde_importes(0, 0, 10) == (0.0, 0.0)


def test_buscar_con_el_nombre_del_banco(monkeypatch):
    import yfinance

    from bolsa import datos

    def falso(q, max_results=15, news_count=0):
        # Como Yahoo: con el nombre completo no da nada; con «bankinter bolsa», las dos clases
        quotes = [] if "espana" in q.lower() or "españa" in q.lower() else [
            {"symbol": "0P0001DEY6.F", "longname": "Bankinter Bolsa España C FI", "quoteType": "MUTUALFUND"},
            {"symbol": "0P00000PGI.F", "longname": "Bankinter Bolsa España R FI", "quoteType": "MUTUALFUND"}]
        return type("R", (), {"quotes": quotes})()

    monkeypatch.setattr(yfinance, "Search", falso)
    assert datos.buscar_simbolos("BANKINTER BOLSA ESPAÑA FI - R")[0]["symbol"] == "0P00000PGI.F"
    assert datos.buscar_simbolo("Bankinter Bolsa España FI - C")["symbol"] == "0P0001DEY6.F"


def test_corregir_una_posicion_mal_apuntada():
    from bolsa import cartera, costes, renta

    cr = cartera.nueva(None)
    cartera.comprar(cr, "SAN.MC", 100, 12.0, costes.Tarifa(), "2026-09-01", None, nota="a mano")
    assert cartera.corregir(cr, "SAN.MC", 150, 11.5, "2026-08-20") is None
    pos = cr["posiciones"]["SAN.MC"]
    assert (pos["acciones"], pos["precio_medio"], pos["fecha"]) == (150, 11.5, "2026-08-20")
    compras = [h for h in cr["historial"] if h["ticker"] == "SAN.MC"]
    assert len(compras) == 1 and compras[0]["acciones"] == 150         # una sola compra, la buena
    assert renta.acciones_en(cr["historial"], "SAN.MC", pd.Timestamp("2026-09-01")) == 150
    # con ventas ya registradas, no se tocan (son tu Renta)
    cartera.vender(cr, "SAN.MC", 50, 13.0, costes.Tarifa(), "2026-10-01")
    assert cartera.corregir(cr, "SAN.MC", 90, 11.5) is None
    assert [h["tipo"] for h in cr["historial"]] == ["Compra", "Venta", "Corrección"]
    assert cartera.corregir(cr, "XXX", 1, 1) and cartera.corregir(cr, "SAN.MC", 0, 1)


def test_cotizaciones_en_bloque_se_pausan_si_yahoo_las_rechaza(monkeypatch):
    from yfinance.data import YfData

    from bolsa import datos

    llamadas = []

    def rechazo(self, url, params=None, timeout=None):
        llamadas.append(1)
        raise RuntimeError("401 Invalid Crumb")

    monkeypatch.setattr(YfData, "get_raw_json", rechazo)
    monkeypatch.setitem(datos._BLOQUE_EN_PAUSA, "hasta", 0.0)
    assert datos.cotizaciones_bloque(["A", "B"]) == {} and len(llamadas) == 1
    assert datos.cotizaciones_bloque(["A", "B"]) == {} and len(llamadas) == 1      # en pausa: ni lo intenta


def test_calculos_recordados_mientras_no_cambian_los_datos():
    import numpy as np

    from bolsa import senales
    from bolsa.memo import memorizar

    veces = []

    @memorizar(4)
    def pesado(df, n=1):
        veces.append(1)
        return df["Close"].sum() * n

    df = pd.DataFrame({"Close": np.arange(300.0)}, index=pd.bdate_range("2025-01-01", periods=300))
    assert pesado(df) == pesado(df.copy()) and len(veces) == 1      # mismos datos: no se recalcula
    df2 = df.copy()
    df2.iloc[-1, 0] = 1000.0                                          # llega un precio nuevo
    assert pesado(df2) != pesado(df) and len(veces) == 2
    pesado(df, n=2)
    assert len(veces) == 3
    # evaluar devuelve una copia: modificarla no estropea lo guardado
    datos_ = pd.DataFrame({"Open": np.linspace(10, 20, 300), "High": np.linspace(10.2, 20.2, 300),
                           "Low": np.linspace(9.8, 19.8, 300), "Close": np.linspace(10, 20, 300), "Volume": 1e6},
                          index=pd.bdate_range("2025-01-01", periods=300))
    a = senales.evaluar("X", datos_)
    a.avisos.append("tocado")
    assert "tocado" not in senales.evaluar("X", datos_).avisos


def test_refresco_mas_lento_con_la_bolsa_cerrada(monkeypatch):
    import ui_comun
    from bolsa import horario

    monkeypatch.setattr(horario, "estado_mercado", lambda t, ahora=None: {"abierto": t == "AAPL"})
    assert ui_comun.segundos_refresco() == ui_comun.SEGUNDOS_REFRESCO == 60
    monkeypatch.setattr(horario, "estado_mercado", lambda t, ahora=None: {"abierto": False})
    assert ui_comun.segundos_refresco() == ui_comun.SEGUNDOS_REFRESCO_CERRADO == 600


def test_fundamentales_se_comparten_entre_listas(monkeypatch):
    import ui_comun
    from bolsa import datos

    pedidos = []
    monkeypatch.setattr(datos, "fundamentales", lambda t: pedidos.append(t) or {"trailingPE": 10.0})
    ui_comun.olvidar_datos_al_dia()
    ui_comun.cargar_fundamentales_varios(("A", "B", "C"))
    ui_comun.cargar_fundamentales_varios(("A", "C"))            # otra lista con los mismos valores: nada nuevo
    assert ui_comun.cargar_fundamentales("B") == {"trailingPE": 10.0}
    assert sorted(pedidos) == ["A", "B", "C"]
    ui_comun.olvidar_datos_al_dia()


def test_fundamentales_vacios_se_reintentan_pronto(monkeypatch):
    import time as _t

    import ui_comun
    from bolsa import datos

    respuestas = [{}, {"trailingPE": 9.0}]
    monkeypatch.setattr(datos, "fundamentales", lambda t: respuestas.pop(0))
    ui_comun.olvidar_datos_al_dia()
    assert ui_comun.cargar_fundamentales("X") == {}                  # Yahoo falla: vacío
    assert ui_comun.cargar_fundamentales("X") == {} and len(respuestas) == 1   # no se reintenta en seguida
    cuando, vacio = ui_comun._FUNDAMENTALES.datos["X"]
    ui_comun._FUNDAMENTALES.datos["X"] = (cuando - 601, vacio)             # pasados 10 minutos...
    assert ui_comun.cargar_fundamentales("X") == {"trailingPE": 9.0}  # ...se vuelve a pedir
    ui_comun.olvidar_datos_al_dia()
    assert _t.time()


def test_guardados_sobreviven_a_un_reinicio_y_se_renuevan_por_detras(tmp_path):
    import threading
    import time as _t

    from bolsa.guardados import Guardados

    pedidos, sigue = [], threading.Event()

    def bajar(ts):
        pedidos.append(list(ts))
        if len(pedidos) > 1:
            sigue.wait(5)
        return {t: {"v": len(pedidos)} for t in ts}

    a = Guardados("prueba", 3600, bajar, carpeta=lambda: tmp_path)
    assert a.varios(["A", "B"]) == {"A": {"v": 1}, "B": {"v": 1}}
    for _ in range(100):                          # se escribe en disco por detrás
        if (tmp_path / "guardados_prueba.pkl").exists():
            break
        _t.sleep(0.02)
    b = Guardados("prueba", 3600, bajar, carpeta=lambda: tmp_path)       # «reinicio de la app»
    assert b.varios(["A"]) == {"A": {"v": 1}} and len(pedidos) == 1     # sin descargar nada
    b.datos["A"] = (b.datos["A"][0] - 3601, b.datos["A"][1])              # ya es viejo...
    assert b.varios(["A"]) == {"A": {"v": 1}}                            # ...se enseña lo guardado al momento
    sigue.set()
    for _ in range(100):
        if b.datos["A"][1] == {"v": 2}:
            break
        _t.sleep(0.02)
    assert b.varios(["A"]) == {"A": {"v": 2}}                            # y se ha renovado por detrás


def test_guardados_un_fallo_no_borra_lo_bueno(tmp_path):
    from bolsa.guardados import Guardados

    respuestas = [{"A": {"v": 1}}, {}]
    g = Guardados("fallo", 3600, lambda ts: respuestas.pop(0))
    g.varios(["A"])
    g.datos["A"] = (g.datos["A"][0] - 3601, g.datos["A"][1])
    g._bajar_y_guardar(["A"])                     # Yahoo falla al renovar
    assert g.varios(["A"]) == {"A": {"v": 1}}


def test_orden_limitada_cuanto_ganas_o_pierdes():
    import pytest

    from bolsa import costes

    t = costes.Tarifa()
    r = costes.resultado_orden(100, 65.0, 67.0, "SAN.MC", t)       # compras 100 a 65 y vendes a 67
    assert r["bruto"] == pytest.approx(200.0)
    assert r["gasto_compra"] == pytest.approx(9.0 + 6500 * 0.002)   # 8 € + canon 1 € + tasa Tobin 0,2 %
    assert r["gasto_venta"] == pytest.approx(9.0)
    assert r["neto"] == pytest.approx(169.0) and r["limpio"] == pytest.approx(169.0 * 0.81)
    ya = costes.resultado_orden(100, 65.0, 62.0, "SAN.MC", t, ya_comprada=True)   # ya las tienes: solo la venta
    assert ya["neto"] == pytest.approx(-309.0) and ya["irpf"] == 0
    p = costes.precio_sin_perder(100, 65.0, "SAN.MC", t)
    assert 65.0 < p < 65.5
    assert abs(costes.resultado_orden(100, 65.0, p, "SAN.MC", t)["neto"]) < 0.01


def test_pendientes_olvidan_los_valores_que_ya_no_tienes():
    from datetime import date

    from bolsa import agenda, alertas

    cuenta = {"posiciones": {"SAN.MC": {}},
              "alertas": [
                  {"id": 1, "ticker": "SAN.MC", "nombre": "Santander", "tipo": "baja", "precio": 10.0,
                   "nota": alertas.NOTA_ALARMA, "creada": "2026-11-01", "disparada": "2026-12-01", "precio_disparo": 9.9},
                  {"id": 2, "ticker": "IDR.MC", "nombre": "Indra", "tipo": "baja", "precio": 40.0,
                   "nota": alertas.NOTA_ALARMA, "creada": "2026-11-01", "disparada": "2026-12-01", "precio_disparo": 39},
                  {"id": 3, "ticker": "ITX.MC", "nombre": "Inditex", "tipo": "baja", "precio": 50.0,
                   "nota": "Desde mi lista", "creada": "2026-11-01", "disparada": "2026-12-01", "precio_disparo": 49}],
              "diario": [
                  {"id": 1, "ticker": "IDR.MC", "nombre": "Indra", "accion": "Compra", "revisar": "2026-12-01"},
                  {"id": 2, "ticker": "SAN.MC", "nombre": "Santander", "accion": "Compra", "revisar": "2026-12-01"},
                  {"id": 3, "ticker": "REP.MC", "nombre": "Repsol", "accion": "Idea para vigilar",
                   "revisar": "2026-12-01"}]}
    textos = " ".join(x["titulo"] + x["texto"] for x in agenda.pendientes(cuenta, date(2026, 12, 17)))
    assert "Santander" in textos and "Inditex" in textos and "Repsol" in textos    # lo tuyo y lo que vigilas
    assert "Indra" not in textos                                                     # ya no la tienes
    assert alertas.quitar_huerfanas(cuenta)
    assert [a["ticker"] for a in cuenta["alertas"]] == ["SAN.MC", "ITX.MC"]
    assert not alertas.quitar_huerfanas(cuenta)
