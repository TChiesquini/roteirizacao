import googlemaps
import folium
import polyline
import urllib.parse
from datetime import timedelta
import os

# CONFIGURAÇÕES
API_KEY = 'AIzaSyAqtijcaFXGlRaYHjmo3PpS5cs7RX2lyHg'
LIMITE_PESO = 25  # kg por veículo
CUSTO_POR_KM = 1  # R$ por km
CD_ENDERECO = "Av. Fernando Antônio, 01 - Jardim América, Cariacica - ES, 29141"

gmaps = googlemaps.Client(key=API_KEY)

import os
import folium
import polyline

def calcular_rotas(entregas):
    try:
        # 1. Agrupa entregas por peso (bin packing simples)
        rotas = []
        lote_atual = []
        peso_atual = 0
        custo_total = 0

        for entrega in entregas:
            if peso_atual + entrega['peso'] > LIMITE_PESO:
                rotas.append(lote_atual)
                lote_atual = []
                peso_atual = 0
            lote_atual.append(entrega)
            peso_atual += entrega['peso']

        if lote_atual:
            rotas.append(lote_atual)

        rotas_formatadas = []

        # Garante a existência da pasta de mapas
        if not os.path.exists("mapas"):
            os.makedirs("mapas")

        # 2. Processa cada rota
        for i, lote in enumerate(rotas):
            waypoints = [entrega['endereco'] for entrega in lote]
            origem = CD_ENDERECO
            destino = waypoints[-1]
            intermediarias = waypoints[:-1]

            waypoints_str = "optimize:true|" + "|".join(intermediarias) if intermediarias else ""

            rota = gmaps.directions(
                origin=origem,
                destination=destino,
                waypoints=waypoints_str,
                mode="driving",
                departure_time="now"
            )

            rota_info = rota[0]
            waypoint_order = rota_info.get('waypoint_order', list(range(len(intermediarias))))
            rota_otimizada = [origem] + [intermediarias[i] for i in waypoint_order] + [destino]

            distancia_total = sum(leg['distance']['value'] for leg in rota_info['legs'])  # metros
            duracao_total = sum(leg['duration']['value'] for leg in rota_info['legs'])    # segundos
            km = distancia_total / 1000
            custo = km * CUSTO_POR_KM
            custo_total += custo

            # 3. Gera mapa interativo com folium
            mapa = folium.Map(location=[-20.3185, -40.3382], zoom_start=7)

            pontos = []
            for leg in rota_info['legs']:
                pontos += polyline.decode(leg['steps'][0]['polyline']['points'])

            folium.PolyLine(pontos, color='blue', weight=5, opacity=0.8).add_to(mapa)
            folium.Marker(pontos[0], tooltip="Origem", icon=folium.Icon(color="green")).add_to(mapa)
            folium.Marker(pontos[-1], tooltip="Destino", icon=folium.Icon(color="red")).add_to(mapa)

            nome_arquivo = f"mapas/rota_veiculo_{i+1}.html"
            mapa.save(nome_arquivo)

            # 4. Adiciona informações ao resultado
            rotas_formatadas.append({
                "veiculo": i + 1,
                "entregas": [  # lista simplificada
                    {
                        "pedido": e['pedido'],
                        "cliente": e['cliente'],
                        "peso": e['peso'],
                        "endereco": e['endereco']
                    } for e in lote
                ],
                "distancia_km": round(km, 2),
                "tempo": str(timedelta(seconds=duracao_total)),
                "custo": round(custo, 2),
                "mapa_url": f"/mapas/rota_veiculo_{i + 1}.html",
                "google_maps_url": gerar_url_google_maps(origem, destino, intermediarias, waypoint_order)
            })

        return {
            "total_veiculos": len(rotas),
            "rotas": rotas_formatadas,
            "custo_total": round(custo_total, 2),
            "metadata": {
                "cd_endereco": CD_ENDERECO,
                "limite_peso": LIMITE_PESO,
                "custo_por_km": CUSTO_POR_KM
            }
        }

    except Exception as e:
        raise ValueError(f"Erro no cálculo de rotas: {str(e)}")

def gerar_url_google_maps(origem, destino, intermediarias, waypoint_order):
    origin_enc = urllib.parse.quote(origem)
    destination_enc = urllib.parse.quote(destino)
    waypoints_enc = "|".join([urllib.parse.quote(intermediarias[i]) for i in waypoint_order]) if intermediarias else ""

    url_maps = f"https://www.google.com/maps/dir/?api=1&origin={origin_enc}&destination={destination_enc}&travelmode=driving"
    if waypoints_enc:
        url_maps += f"&waypoints={waypoints_enc}"

    return url_maps