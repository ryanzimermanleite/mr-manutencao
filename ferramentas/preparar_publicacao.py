"""Monta a pasta de publicação do site da MR para o domínio mrmanutencao.com.br.

Uso (na pasta do site):  python ferramentas/preparar_publicacao.py
   ou dois cliques em:   ferramentas/preparar_publicacao.bat
   (ferramentas/enviar_ftp.bat roda este script e depois envia o resultado por FTP)

Gera, sem alterar os arquivos originais (a prévia do GitHub continua escondida do Google):
  publicar/site/             -> o que vai para a pasta do domínio no servidor (public_html)
  publicar/<domínio>.zip     -> o mesmo conteúdo em zip, para enviar pelo gerenciador de arquivos
  publicar/COMO_PUBLICAR.txt -> passo a passo

Ajustes feitos só na cópia:
  - tira a marca "noindex" que impede o Google de indexar a prévia;
  - coloca o endereço definitivo no canonical, no og:url, na imagem de compartilhamento e nos dados do Google;
  - cria robots.txt, sitemap.xml e .htaccess (https obrigatório, cabeçalhos de segurança, cache e compressão).
Depois de qualquer mudança no site, rode de novo e suba o conteúdo novo.
"""
import base64
import hashlib
import re
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

# O e-mail (mr@mrmanutencao.com.br) fica na Hostinger da agência que fez o site antigo e não muda:
# publicar o site novo mexe só nos registros do site (@ e www), nunca no MX/SPF.
DOMINIO = "mrmanutencao.com.br"
NOME = "MR"
URL = f"https://{DOMINIO}/"

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "publicar"
SITE = SAIDA / "site"
ZIP = SAIDA / f"{DOMINIO}.zip"
IGNORAR = shutil.ignore_patterns("Thumbs.db", "desktop.ini", ".DS_Store")


def trocar(html: str, antigo: str, novo: str, nome: str, regex: bool = False) -> str:
    """Substitui exatamente uma ocorrência; para tudo se não achar (o index mudou e o script precisa de ajuste)."""
    if regex:
        resultado, n = re.subn(antigo, lambda _m: novo, html)
    else:
        n = html.count(antigo)
        resultado = html.replace(antigo, novo)
    if n != 1:
        sys.exit(f"ERRO: ajuste '{nome}' encontrou {n} ocorrências no index.html (esperava 1). Nada foi publicado.")
    return resultado


def ajustar_index(html: str) -> str:
    nl = "\r\n" if "\r\n" in html else "\n"
    html = trocar(html,
                  r'[ \t]*<!-- Prévia temporária[^\n]*-->\r?\n[ \t]*<meta name="robots" content="noindex, nofollow">',
                  f'  <link rel="canonical" href="{URL}">',
                  "tirar noindex", regex=True)
    html = trocar(html, '<meta property="og:type" content="website">',
                  f'<meta property="og:type" content="website">{nl}  <meta property="og:url" content="{URL}">',
                  "og:url")
    html = trocar(html, '<meta property="og:image" content="assets/img/og.jpg">',
                  f'<meta property="og:image" content="{URL}assets/img/og.jpg">{nl}'
                  f'  <meta property="og:image:width" content="1200">{nl}'
                  f'  <meta property="og:image:height" content="630">',
                  "og:image")
    html = trocar(html, '"name": "MR Manutenção Industrial e Comercial",',
                  f'"name": "MR Manutenção Industrial e Comercial",{nl}'
                  f'    "url": "{URL}",{nl}'
                  f'    "image": "{URL}assets/img/og.jpg",{nl}'
                  f'    "logo": "{URL}assets/img/marca/logo.png",',
                  "dados do Google")
    if "noindex" in html:
        sys.exit("ERRO: ainda sobrou 'noindex' no index.html. Nada foi publicado.")
    return html


ROBOTS = f"""User-agent: *
Allow: /

Sitemap: {URL}sitemap.xml
"""

SITEMAP = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{URL}</loc>
    <lastmod>{date.today().isoformat()}</lastmod>
  </url>
</urlset>
"""


def hashes_scripts_inline(html: str) -> list[str]:
    """Hash de cada <script> escrito dentro do index.html, para a política de segurança (CSP) liberar só eles.

    É recalculado a cada publicação, então mudar esses scripts não quebra o site.
    Blocos de dados (como o JSON-LD do Google) não executam e ficam de fora.
    """
    hashes = []
    for m in re.finditer(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I):
        atributos, corpo = m.group(1), m.group(2)
        if re.search(r"\bsrc\s*=", atributos, re.I):
            continue
        tipo = re.search(r'\btype\s*=\s*"([^"]*)"', atributos, re.I)
        if tipo and tipo.group(1).strip().lower() not in ("", "text/javascript", "application/javascript", "module"):
            continue
        corpo = corpo.replace("\r\n", "\n").replace("\r", "\n")  # o navegador lê as quebras de linha assim
        digest = base64.b64encode(hashlib.sha256(corpo.encode("utf-8")).digest()).decode("ascii")
        hashes.append(f"'sha256-{digest}'")
    return hashes


def politica_seguranca(html: str) -> str:
    """O que o navegador pode carregar: só o próprio site, o three.js do cdnjs e as fontes do Google."""
    if re.search(r"\son[a-z]+\s*=", html, re.I):
        sys.exit("ERRO: o index.html tem atributo onclick/onsubmit/etc., que a política de segurança bloqueia. "
                 "Passe o código para o assets/js/main.js. Nada foi publicado.")
    if re.search(r"\sstyle\s*=", html, re.I) or re.search(r"<style\b", html, re.I):
        sys.exit("ERRO: o index.html tem estilo escrito no HTML, que a política de segurança bloqueia. "
                 "Passe para o assets/css/style.css. Nada foi publicado.")
    return "; ".join([
        "default-src 'self'",
        " ".join(["script-src 'self' https://cdnjs.cloudflare.com", *hashes_scripts_inline(html)]),
        "style-src 'self' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'self'",
        "upgrade-insecure-requests",
    ])


def montar_htaccess(csp: str) -> str:
    return f"""# Site da {NOME} (estático: só HTML, CSS, JS e imagens)
DirectoryIndex index.html

<IfModule mod_rewrite.c>
  RewriteEngine On

  # www vira o endereço sem www, sempre com https
  RewriteCond %{{REQUEST_URI}} !^/\\.well-known/
  RewriteCond %{{HTTP_HOST}} ^www\\.(.+)$ [NC]
  RewriteRule ^ https://%1%{{REQUEST_URI}} [R=301,L,NE]

  # http vira https (a pasta .well-known fica livre para o painel emitir e renovar o certificado)
  RewriteCond %{{REQUEST_URI}} !^/\\.well-known/
  RewriteCond %{{HTTPS}} !=on
  RewriteCond %{{HTTP:X-Forwarded-Proto}} !=https
  RewriteRule ^ https://%{{HTTP_HOST}}%{{REQUEST_URI}} [R=301,L,NE]

  # Endereços do site antigo (painel da agência) voltam para a página inicial
  RewriteRule ^(login|painel)(/.*)?$ / [R=301,L]
</IfModule>

# Segurança: só https, nada de abrir o site dentro de outro, e só carrega o que o site usa
<IfModule mod_headers.c>
  Header set Strict-Transport-Security "max-age=31536000"
  Header set X-Content-Type-Options "nosniff"
  Header set X-Frame-Options "SAMEORIGIN"
  Header set Referrer-Policy "strict-origin-when-cross-origin"
  Header set Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
  Header set Content-Security-Policy "{csp}"
</IfModule>

# Cache no navegador: a página sempre atualizada; estilos, scripts e imagens guardados por um tempo
<IfModule mod_expires.c>
  ExpiresActive On
  ExpiresByType text/html "access plus 0 seconds"
  ExpiresByType text/css "access plus 7 days"
  ExpiresByType application/javascript "access plus 7 days"
  ExpiresByType text/javascript "access plus 7 days"
  ExpiresByType image/webp "access plus 30 days"
  ExpiresByType image/jpeg "access plus 30 days"
  ExpiresByType image/png "access plus 30 days"
  ExpiresByType image/svg+xml "access plus 30 days"
</IfModule>

# Compressão do texto (deixa o site mais leve no 4G)
<IfModule mod_deflate.c>
  AddOutputFilterByType DEFLATE text/html text/css text/plain text/xml application/xml application/javascript text/javascript image/svg+xml
</IfModule>
"""


INSTRUCOES = f"""COMO PUBLICAR O SITE NOVO DA MR EM {DOMINIO}
=====================================================

QUEM CUIDA DO QUÊ HOJE
- Domínio: Registro.br, em nome do cliente (usuário JESRO117).
- DNS: Cloudflare, na conta da agência que fez o site antigo.
- Site antigo e e-mail (mr@{DOMINIO}): hospedagem Hostinger da agência.

E-MAIL: NÃO MEXER EM NADA
- O e-mail continua na Hostinger da agência. Para trocar o site, mudam só os registros
  do site ("@" e "www"). Os registros MX, SPF (TXT) e os demais ficam exatamente como estão.
- Na Hostinger do cliente, NÃO criar conta de e-mail para {DOMINIO}.
- Se um dia o contrato com a agência acabar, o e-mail para junto: antes disso, ele precisa mudar de lugar.

ANTES DE TROCAR
- O painel antigo (/painel) deixa de existir no domínio. Se houver algo a guardar nele
  (os leads, por exemplo), baixar antes.

1. HOSPEDAGEM DO CLIENTE (hPanel da Hostinger)
- Criar um site com o domínio {DOMINIO} ("usar um domínio que já tenho").
- Se o hPanel recusar dizendo que o domínio já está em uso em outra conta, é a conta da
  agência (por causa do e-mail). Falar com o suporte da Hostinger, sem tirar nada da conta da agência.
- Anotar o endereço IP do site que o hPanel mostrar (em Detalhes do site / Apontar domínio).
  É esse IP que a agência vai usar no passo 3.

2. ENVIAR OS ARQUIVOS (pode ser antes da troca do DNS: assim o site novo já está lá quando ela acontecer)

OPÇÃO A: SCRIPT PRONTO (FTP)
1. Dois cliques em  ferramentas\\enviar_ftp.bat
2. Digitar servidor, usuário e senha do FTP da hospedagem do cliente quando ele pedir
   (a senha não aparece e não fica salva).
3. Conferir a pasta de destino que ele mostrar e confirmar. Ele só envia e substitui arquivos; não apaga nada.
4. Para conferir depois, sem enviar nada: dois cliques em  ferramentas\\conferir_ftp.bat

OPÇÃO B: GERENCIADOR DE ARQUIVOS DO hPanel
1. Abrir o gerenciador de arquivos e entrar em public_html do domínio.
2. Enviar o arquivo  publicar\\{DOMINIO}.zip  e usar "Extrair" ali mesmo.
3. Conferir que index.html ficou direto dentro de public_html (e não numa subpasta).
   Apagar o zip e o default.php de exemplo da Hostinger, se houver.

3. DNS (pedir para a agência, que administra a Cloudflare)
- Trocar só estes dois registros, com a nuvem CINZA ("somente DNS"):
    A      {DOMINIO}       ->  IP do passo 1
    A      www             ->  IP do passo 1   (ou CNAME www -> {DOMINIO})
- Não mexer em MX, TXT (SPF/DKIM/DMARC) nem nos outros registros.
- A troca vale em minutos.

4. CERTIFICADO SSL (https)
- Depois que o DNS apontar, no hPanel, em SSL: instalar o certificado grátis para {DOMINIO}.
- O .htaccess deste pacote já manda http para https e www para o endereço sem www.

DEPOIS DE SUBIR
- Abrir {URL} no computador e no celular. Conferir o cadeado, o 3D da abertura,
  o simulador e os botões do WhatsApp.
- Mandar um e-mail de teste para mr@{DOMINIO} e conferir que chegou (o e-mail não deveria mudar).
- Opcional: testar os cabeçalhos de segurança em https://securityheaders.com
- Opcional: cadastrar o site no Google Search Console e enviar {URL}sitemap.xml.

SE O SITE NÃO ABRIR DEPOIS DE SUBIR
- "Muitos redirecionamentos", página em branco ou erro 500: apagar o arquivo .htaccess no servidor
  (pelo gerenciador de arquivos) faz o site voltar na hora. Depois, ajustar o script e enviar de novo.
- Erro de segurança/cadeado: o certificado SSL ainda não saiu. Esperar ou reinstalar no hPanel.
- Ainda aparece o site antigo: o DNS ainda não foi trocado, ou a nuvem ficou laranja na Cloudflare.

ATUALIZAR NO FUTURO
- Depois de mudar o site, rodar de novo ferramentas\\enviar_ftp.bat.
"""


def main() -> None:
    if SITE.resolve().parent != SAIDA.resolve():
        sys.exit(f"ERRO: pasta de saída inesperada: {SITE}")
    SITE.mkdir(parents=True, exist_ok=True)
    # Esvazia a pasta em vez de apagá-la: assim não trava se ela estiver aberta no Explorer ou num terminal.
    for item in SITE.iterdir():
        if item.is_dir() and not item.is_symlink():
            shutil.rmtree(item)
        else:
            item.unlink()

    with open(RAIZ / "index.html", encoding="utf-8", newline="") as f:
        html = ajustar_index(f.read())
    with open(SITE / "index.html", "w", encoding="utf-8", newline="") as f:
        f.write(html)
    shutil.copytree(RAIZ / "assets", SITE / "assets", ignore=IGNORAR)
    htaccess = montar_htaccess(politica_seguranca(html))
    for nome, texto in ((".htaccess", htaccess), ("robots.txt", ROBOTS), ("sitemap.xml", SITEMAP)):
        (SITE / nome).write_text(texto, encoding="utf-8", newline="\n")
    (SAIDA / "COMO_PUBLICAR.txt").write_text(INSTRUCOES, encoding="utf-8-sig", newline="\r\n")

    arquivos = sorted(p for p in SITE.rglob("*") if p.is_file())
    for antigo in SAIDA.glob("*.zip"):
        antigo.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in arquivos:
            z.write(p, p.relative_to(SITE).as_posix())

    total = sum(p.stat().st_size for p in arquivos)
    print(f"Pasta pronta: {SITE}")
    print(f"Zip pronto:   {ZIP} ({ZIP.stat().st_size / 1e6:.1f} MB)")
    print(f"{len(arquivos)} arquivos, {total / 1e6:.1f} MB, para {URL}")
    print(f"Passo a passo: {SAIDA / 'COMO_PUBLICAR.txt'}")


if __name__ == "__main__":
    main()
