"""Regressões do recomendador. Executar com python -m unittest na pasta filmes."""
import os
import io
import json
import unittest
from unittest.mock import patch

import app


class RecomendacoesTest(unittest.TestCase):
    def setUp(self):
        self.config = patch.dict(os.environ, {"OLLAMA_ENABLED": "false"})
        self.config.start()
        self.addCleanup(self.config.stop)

    def test_filtros_sem_descricao(self):
        intent = app.interpretar_pedido_local({"generos": ["Drama"]})
        self.assertEqual(intent["generos_obrigatorios"], ["Drama"])

    def test_acao_e_aventura_sem_romance(self):
        intent = app.interpretar_pedido_local({"texto": "queria filmes de ação e aventura sem romance"})
        self.assertEqual(set(intent["generos_obrigatorios"]), {"Ação", "Aventura"})
        self.assertIn("Romance", intent["excluir"])
        self.assertEqual(intent["pessoas"], [])

    def test_pessoa_e_direcao(self):
        ator = app.interpretar_pedido_local({"texto": "quero filmes com o ryan gosling"})
        self.assertEqual(ator["pessoas"], ["ryan gosling"])
        diretor = app.interpretar_pedido_local({"texto": "filmes dirigidos por Christopher Nolan"})
        self.assertIn("christopher nolan", diretor["diretores"])
        diretor_com_genero = app.interpretar_pedido_local({"texto": "filmes dirigidos por Christopher Nolan de ficção científica"})
        self.assertIn("christopher nolan", diretor_com_genero["diretores"])
        self.assertEqual(diretor_com_genero["generos_obrigatorios"], ["Ficção científica"])
        ator_com_genero = app.interpretar_pedido_local({"texto": "filmes de Ryan Gosling com romance"})
        self.assertEqual([app.normalizar(nome) for nome in ator_com_genero["pessoas"]], ["ryan gosling"])
        self.assertEqual(ator_com_genero["generos_obrigatorios"], ["Romance"])

    def test_creditos_de_pessoa_sao_cacheados(self):
        cache_key = ("teste ator", "Filme", False)
        app._person_credit_cache.pop(cache_key, None)
        person = {"id": 900001, "name": "Teste Ator", "popularity": 1}
        credit = {"id": 900002, "title": "Filme de Teste", "release_date": "2020-01-01",
                  "genre_ids": [10749], "vote_average": 7.0, "vote_count": 1000, "popularity": 2}
        with patch.object(app, "tmdb_json", side_effect=[{"results": [person]}, {"cast": [credit]}]) as request:
            first = app.buscar_creditos_pessoa("Teste Ator", "Filme")
            second = app.buscar_creditos_pessoa("Teste Ator", "Filme")
        self.assertEqual([item["titulo"] for item in first], ["Filme de Teste"])
        self.assertEqual([item["titulo"] for item in second], ["Filme de Teste"])
        self.assertEqual(request.call_count, 2)
        app._person_credit_cache.pop(cache_key, None)

    def test_retry_de_chamada_transitoria_ao_tmdb(self):
        with patch.object(app, "consultar_json", side_effect=[RuntimeError("conexão instável"), {"results": []}]) as request, \
             patch.object(app.time, "sleep"):
            resultado = app.consultar_json_com_retentativas("https://tmdb.invalid/teste")
        self.assertEqual(resultado, {"results": []})
        self.assertEqual(request.call_count, 2)

    def test_filtro_de_pais_e_metadado_de_resposta(self):
        preferencias = {"pais": "BR", "generos": ["Drama"]}
        params = app.parametros_descoberta(preferencias, "movie", 1)
        self.assertEqual(params["with_origin_country"], "BR")
        payload = {"results": [{"id": 900003, "title": "Filme brasileiro", "release_date": "2020-01-01",
                                "genre_ids": [18], "vote_average": 7.0, "vote_count": 1000}]}
        with patch.object(app, "tmdb_api_key", return_value="configured"), \
             patch.object(app, "consultar_json_com_retentativas", return_value=payload):
            result = app.buscar_tmdb("discover/movie", params)
        self.assertEqual(result[0]["paises"], ["BR"])

    def test_filtro_e_voto_em_cada_candidato(self):
        itens = [{**app.CATALOG[0], "id": str(i), "titulo": str(i), "generos": [genero]} for i, genero in enumerate(["Ação", "Romance", "Ação"])]
        prefs = {"feedback": [{"id":"0", "voto":"dislike", "tipo":"Filme"}, {"id":"9", "voto":"like", "generos":["Ação"]}]}
        resultado = app.recomendar(prefs, use_api=False, candidates=itens)
        self.assertEqual([f["id"] for f in resultado], ["2", "1"])

    def test_disponibilidade_regional(self):
        base = {"id": 1, "runtime": 100, "credits": {"cast":[{"name":"Atriz"}]}, "watch/providers":{"results":{"US":{"buy":[{"provider_name":"Outro"}]}, "BR":{"rent":[{"provider_name":"Loja"}]}}}}
        with patch.object(app, "tmdb_json", return_value=base):
            ficha = app.ficha_tmdb("movie", 1, 0)
        self.assertEqual(ficha["ofertas"], {"Aluguel":["Loja"]})
        self.assertEqual(ficha["elenco"], ["Atriz"])

    def test_tema_da_historia_na_descoberta_e_paginacao(self):
        for pagina in (1, 13):
            params = app.parametros_descoberta({"texto": "missão no espaço sem viagem no tempo"}, "movie", pagina)
            self.assertEqual(params["with_keywords"], "3801")
            self.assertEqual(params["without_keywords"], "4379")

    def test_generos_acao_romance_e_periodo_atual(self):
        pedido = "quero um filme de acao que tenha tambem romance que sejam da atualidade"
        intent = app.interpretar_pedido_local({"texto": pedido})
        self.assertEqual(intent["tipo"], "Filme")
        self.assertEqual(set(intent["generos_obrigatorios"]), {"Ação", "Romance"})
        self.assertEqual(intent["periodo_desde"], app.time.localtime().tm_year - 4)
        params = app.parametros_descoberta({**intent, "texto": pedido, "generos": intent["generos_obrigatorios"]}, "movie", 1)
        self.assertEqual(params["with_genres"], "28,10749")
        self.assertEqual(params["primary_release_date.gte"], f"{app.time.localtime().tm_year - 4}-01-01")

    def test_netflix_em_alta_filtra_regiao_e_ordenacao(self):
        pedido = "quero uma serie da netflix que esteja em alta agora"
        intent = app.interpretar_pedido_local({"texto": pedido})
        self.assertEqual(intent["tipo"], "Série")
        self.assertEqual(intent["provedor_nome"], "Netflix")
        self.assertTrue(intent["em_alta"])
        self.assertIsNone(intent["periodo_desde"])
        params = app.parametros_descoberta({**intent, "provedor_regiao": "BR"}, "tv", 1)
        self.assertEqual(params["with_watch_providers"], "8")
        self.assertEqual(params["watch_region"], "BR")
        self.assertEqual(params["with_watch_monetization_types"], "flatrate")

    def test_busca_em_alta_prioriza_popularidade_atual(self):
        antiga = {**app.CATALOG[0], "id": "antiga", "tipo": "Série", "titulo": "Clássico", "ano": 2010,
                  "generos": [], "temas": [], "sinopse": "", "avaliacao": 9.5, "votos": 50000, "popularidade": 10}
        atual = {**antiga, "id": "atual", "titulo": "Em alta", "ano": 2026,
                 "avaliacao": 7.5, "votos": 1000, "popularidade": 500}
        prefs = {"texto": "quero uma serie da netflix que esteja em alta agora", "tipo": "Série",
                 "provedor_id": "8", "provedor_nome": "Netflix", "em_alta": True,
                 "qualidade_votos_minimos": 100, "qualidade_nota_minima": 6.3}
        resultado = app.recomendar(prefs, use_api=False, candidates=[antiga, atual])
        self.assertEqual([item["titulo"] for item in resultado], ["Em alta", "Clássico"])

    def test_sem_tmdb_nao_troca_filtro_netflix_por_catalogo_geral(self):
        with patch.object(app, "tmdb_api_key", return_value=""):
            resultado = app.recomendar({"provedor_id": "8"})
        self.assertEqual(resultado, [])

    def test_busca_de_candidatos_prioriza_publico(self):
        with patch.object(app, "buscar_lote", return_value=[]) as busca:
            app.buscar_candidatos_recomendacao({"generos":["Ação","Romance"],"periodo_desde":2022},["movie"],paginas=1)
        pedidos = busca.call_args.args[0]
        self.assertEqual(len(pedidos),1)
        self.assertEqual(pedidos[0][1]["with_genres"],"28,10749")
        self.assertEqual(pedidos[0][1]["vote_count.gte"],500)
        self.assertEqual(pedidos[0][1]["vote_average.gte"],6.3)

    def test_filtro_local_de_nota_votos_e_ano(self):
        popular = {**app.CATALOG[0], "id":"1", "ano":2024, "votos":1200, "avaliacao":7.1, "generos":["Ação","Romance"]}
        desconhecido = {**popular, "id":"2", "titulo":"Pouco conhecido", "votos":45}
        mal_avaliado = {**popular, "id":"3", "titulo":"Nota baixa", "avaliacao":5.2}
        antigo = {**popular, "id":"4", "titulo":"Antigo", "ano":2011}
        preferencias={"texto":"filme de ação e romance atual", "tipo":"Filme", "generos":["Ação","Romance"],
                      "periodo_desde":2022}
        with patch.object(app, "tmdb_api_key", return_value="configured"):
            resultado=app.recomendar(preferencias,candidates=[popular,desconhecido,mal_avaliado,antigo])
        self.assertEqual([f["id"] for f in resultado],["1"])

    def test_sinais_publicos_podem_superar_ordem_da_ia(self):
        obscure = {"id":"obscuro", "votos":300, "avaliacao":8.5, "nota_confiavel":7.0,
                   "popularidade":15, "relevancia":80}
        popular = {"id":"popular", "votos":4000, "avaliacao":6.8, "nota_confiavel":6.8,
                   "popularidade":18, "relevancia":50}
        ordered = app.ordenar_por_sinais_publicos([obscure, popular])
        self.assertEqual([item["id"] for item in ordered], ["popular", "obscuro"])

    def test_deduplicacao_e_formatos(self):
        a = {**app.CATALOG[0], "id": "tmdb-1", "titulo":"Um"}
        b = {**a, "id":"tmdb-2", "titulo":"Dois"}
        resultado = app.deduplicar_titulos([a, b, {**b, "titulo":"Um"}, {**a, "tipo":"Série"}])
        self.assertEqual(len(resultado), 2)
        self.assertEqual({f["tipo"] for f in resultado}, {"Série","Filme"})

    def test_ranking_do_ollama_interrompido(self):
        conteudo = json.dumps({"message": {"content": '{"ordem":[2,1,'}}).encode()
        with patch.object(app.urllib.request, "urlopen", return_value=io.BytesIO(conteudo)):
            resultado = app.recomendar_com_ia_local({"texto": "mistério"}, app.CATALOG)
        self.assertEqual([f["id"] for f in resultado[:2]], [app.CATALOG[2]["id"], app.CATALOG[1]["id"]])
        self.assertTrue(resultado[0]["metodo_ia"])


if __name__ == "__main__":
    unittest.main()

