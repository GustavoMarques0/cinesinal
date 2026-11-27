<p align="center">
  <img src="assets/cinesinal-github-banner.svg" width="100%" alt="CineSinal: recomendador de filmes, séries e animações por descrição">
</p>

<p align="center"><strong>Uma busca em português. Sugestões alinhadas ao que você realmente procura.</strong></p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"></a>
  <img alt="TMDB" src="https://img.shields.io/badge/Cat%C3%A1logo-TMDB-01B4E4?logo=themoviedatabase&logoColor=white">
  <img alt="Ollama opcional" src="https://img.shields.io/badge/IA%20local-Ollama%20opcional-222222">
  <img alt="Licença ainda não definida" src="https://img.shields.io/badge/Licen%C3%A7a-a%20definir-555555">
</p>

# CineSinal

O **CineSinal** é um recomendador local de filmes, séries e animações. Em vez de depender apenas de filtros rígidos, você descreve a história que quer assistir; a busca combina esse contexto com catálogo, avaliações e preferências salvas.

## O que o CineSinal oferece

- Busca por descrição, pessoa, gênero, tema, formato, período e país.
- Recomendações com sinopse, nota, volume de avaliações, popularidade, imagens e informações de disponibilidade quando a fonte oferece esses dados.
- Fichas de títulos, tendências, carrosséis, filtros e opção para carregar mais resultados.
- Botões **Gostei** e **Não gostei**, histórico de buscas e biblioteca pessoal.
- Interpretação opcional com Ollama local. O modelo ajuda a entender e ordenar candidatos; ele não inventa títulos.
- Experiência de demonstração quando o TMDB não está configurado ou indisponível.

## Requisitos

- Python 3.10 ou mais recente.
- Conexão com a internet para consultar catálogos e imagens externos.
- Uma chave de API do TMDB para catálogo ampliado, filmografias, tendências e disponibilidade de streaming. Sem a chave, o app usa o catálogo de demonstração e pode ampliar séries pelo TVmaze.
- Ollama e o modelo `llama3.2` são opcionais.

O servidor usa apenas a biblioteca padrão do Python; não é necessário instalar pacotes com `pip`.

## Iniciar no Windows

Abra o PowerShell nesta pasta e execute:

```powershell
python app.py
```

Depois, acesse <http://127.0.0.1:8000/> no navegador. Para encerrar, volte à janela do servidor e pressione `Ctrl+C`. O servidor inicia quando você o executa; o projeto não precisa iniciar junto com o Windows.

Também é possível abrir `iniciar_cinesinal.cmd` com dois cliques. O atalho verifica se o servidor já está funcionando e, se necessário, inicia-o antes de abrir o navegador.

## Configurar o TMDB

Crie uma chave de API na sua conta TMDB e guarde-a apenas no computador. Você pode criar um arquivo local a partir do exemplo:

```powershell
Copy-Item .env.example .env
```

Edite `.env` e substitua o texto de exemplo pela sua chave:

```text
TMDB_API_KEY=sua_chave_aqui
```

Reinicie o CineSinal depois de alterar a configuração. O app também reconhece as variáveis de ambiente `TMDB_API_KEY` e `API_TMDB_KEY`. **Nunca publique ou compartilhe o arquivo `.env` nem uma chave real.** O `.gitignore` deste projeto exclui esse arquivo.

## Ollama (opcional)

Se Ollama estiver instalado e aberto, o CineSinal tenta usar o modelo `llama3.2` em `http://127.0.0.1:11434`. Se precisar baixar o modelo:

```powershell
ollama pull llama3.2
```

É possível ajustar `OLLAMA_MODEL`, `OLLAMA_BASE_URL` ou `OLLAMA_ENABLED` no ambiente ou no `.env`. Para desativar a integração, use `OLLAMA_ENABLED=false`. O projeto não usa a API da OpenAI.

## Como funciona a recomendação

1. A busca interpreta a descrição e combina as condições reconhecidas com os filtros selecionados. Quando a pessoa exige mais de um gênero, a seleção tenta manter todos eles.
2. O servidor consulta o TMDB para buscar títulos, créditos de pessoas, palavras-chave, tendências e disponibilidade regional. A disponibilidade de serviços pode mudar.
3. Os candidatos são organizados por compatibilidade, nota, quantidade de avaliações, popularidade e preferências salvas. Em pesquisas por títulos atuais, os sinais de popularidade são recentes; nota e popularidade não garantem que uma sugestão combine com cada pessoa.
4. A aplicação remove duplicatas e permite carregar mais páginas do catálogo. O tamanho e a precisão dos resultados dependem da busca, dos dados disponíveis e da conexão com os serviços externos.

O Ollama é opcional e pode ajudar na interpretação e ordenação. Se não estiver disponível, o CineSinal continua com as regras locais de interpretação.

## Privacidade e dados

- O CineSinal roda localmente por padrão em `127.0.0.1`; não inclui contas nem sincronização entre dispositivos.
- Histórico, avaliações pessoais e biblioteca são guardados no armazenamento do navegador deste dispositivo. Limpar os dados do navegador remove essas informações.
- A chave do TMDB fica no servidor local e não deve ser adicionada ao código, ao catálogo ou ao GitHub.
- As consultas ao TMDB, TVmaze e Ollama dependem dos respectivos serviços e configurações. Imagens e metadados podem ser fornecidos por esses serviços e pelos titulares dos direitos.

## Verificar

Na pasta do projeto, execute os testes automatizados:

```powershell
python -m unittest -v test_app
```

Também é possível conferir a sintaxe do JavaScript e do Python:

```powershell
node --check app.js
python -m py_compile app.py
```

## Fontes e atribuição

- [The Movie Database (TMDB)](https://www.themoviedb.org/) — catálogo, imagens, avaliações, tendências e provedores quando disponíveis.
- [TVmaze API](https://www.tvmaze.com/api) — fonte complementar de séries.
- [JustWatch Brasil](https://www.justwatch.com/br) — informações de disponibilidade de streaming fornecidas através do TMDB.
- [Letterboxd FAQ](https://letterboxd.com/faq/) — referência para listas pessoais e registro de títulos assistidos.

The site displays the official TMDB logo for attribution and this notice: “This product uses the TMDB API but is not endorsed or certified by TMDB.” The logo and catalog content belong to their respective rights holders; this repository does not grant rights to them.

Review the [TMDB API FAQ](https://developer.themoviedb.org/docs/faq) and [official logo and attribution guidance](https://www.themoviedb.org/about/logos-attribution) before changing how TMDB data or images are used.

## GitHub e licença

Use esta pasta como raiz do repositório independente **CineSinal**. O código ainda não tem uma licença escolhida; publicar o repositório não concede automaticamente permissão para outras pessoas reutilizarem o código. Escolha uma licença antes de aceitar contribuições ou autorizar reutilização. Respeite também os termos e créditos das fontes de dados e imagens.

