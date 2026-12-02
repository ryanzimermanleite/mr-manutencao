"""Envia o site pronto (publicar/site) para a hospedagem por FTP.

Uso: dois cliques em ferramentas/enviar_ftp.bat
     (ele monta o pacote com preparar_publicacao.py e depois chama este script)
     python ferramentas/enviar_ftp.py --simular   mostra o que seria enviado, sem conectar
     python ferramentas/enviar_ftp.py --conferir  (ou conferir_ftp.bat) confere o que está no servidor,
                                                  sem enviar nada

- Pede servidor, usuário e senha na hora. A senha não aparece na tela e não fica salva em lugar nenhum.
- Tenta primeiro a conexão criptografada (FTPS). Só usa FTP comum se você confirmar.
- Mostra a pasta de destino e pede confirmação antes de enviar.
- Só envia e substitui arquivos. Não apaga nada no servidor.
"""
import ftplib
import getpass
import posixpath
import ssl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preparar_publicacao import DOMINIO, NOME, SITE  # noqa: E402

TEMPO_LIMITE = 60


class FTPS(ftplib.FTP_TLS):
    """FTPS que reaproveita a sessão criptografada na transferência (alguns servidores exigem)."""

    def ntransfercmd(self, cmd, rest=None):
        conexao, tamanho = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conexao = self.context.wrap_socket(conexao, server_hostname=self.host, session=self.sock.session)
        return conexao, tamanho


def perguntar(texto: str, padrao: str = "") -> str:
    extra = f" [{padrao}]" if padrao else ""
    resposta = input(f"{texto}{extra}: ").strip()
    return resposta or padrao


def confirmar(texto: str, padrao: bool = True) -> bool:
    resposta = input(f"{texto} ({'S/n' if padrao else 's/N'}): ").strip().lower()
    if not resposta:
        return padrao
    return resposta in ("s", "sim", "y", "yes")


def parar(mensagem: str) -> None:
    print(f"\n{mensagem}")
    sys.exit(1)


def separar_servidor(texto: str) -> tuple[str, int]:
    """Aceita '1.2.3.4', 'ftp://1.2.3.4', 'ftp.dominio.com:21' e devolve (servidor, porta)."""
    texto = texto.strip()
    if texto.lower().startswith("sftp://"):
        parar("Este script usa FTP/FTPS (porta 21). Para SFTP, use o FileZilla (ver publicar/COMO_PUBLICAR.txt).")
    for prefixo in ("ftp://", "ftps://"):
        if texto.lower().startswith(prefixo):
            texto = texto[len(prefixo):]
    texto = texto.split("/")[0]
    if texto.count(":") == 1:
        servidor, porta = texto.split(":")
        return servidor, int(porta)
    return texto, 21


def arquivos_do_site() -> list[Path]:
    """Todos os arquivos do pacote, com o index.html da raiz por último (o site só muda quando tudo já chegou)."""
    arquivos = [p for p in SITE.rglob("*") if p.is_file()]
    return sorted(arquivos, key=lambda p: (p == SITE / "index.html", p.relative_to(SITE).as_posix()))


def pastas_do_site(arquivos: list[Path]) -> list[str]:
    """Todas as subpastas, de cima para baixo, para criar as de cima antes das de dentro."""
    pastas = set()
    for p in arquivos:
        partes = p.relative_to(SITE).parts[:-1]
        for i in range(1, len(partes) + 1):
            pastas.add("/".join(partes[:i]))
    return sorted(pastas, key=lambda s: (s.count("/"), s))


def conectar(servidor: str, porta: int, usuario: str, senha: str) -> ftplib.FTP:
    print(f"\nConectando em {servidor}:{porta}...")
    ftp = FTPS(timeout=TEMPO_LIMITE)
    try:
        ftp.connect(servidor, porta)
    except OSError as erro:
        parar(f"Não consegui falar com o servidor ({erro}). Confira o endereço e a internet.")
    try:
        ftp.auth()
        criptografado = True
    except (ftplib.Error, ssl.SSLError, OSError) as erro:
        print(f"O servidor não aceitou conexão criptografada ({erro}).")
        if not confirmar("Continuar com FTP comum? A senha vai pela internet sem criptografia", padrao=False):
            parar("Nada foi enviado.")
        ftp.close()
        ftp = ftplib.FTP(timeout=TEMPO_LIMITE)
        ftp.connect(servidor, porta)
        criptografado = False
    try:
        ftp.login(usuario, senha)
    except ftplib.error_perm as erro:
        parar(f"O servidor recusou o login ({erro}). Confira usuário e senha. Nada foi enviado.")
    if criptografado:
        ftp.prot_p()
        print("Conectado com criptografia (FTPS).")
    else:
        print("Conectado sem criptografia (FTP comum).")
    # Modo binário desde o início: alguns servidores só informam o tamanho dos arquivos nesse modo.
    ftp.voidcmd("TYPE I")
    return ftp


def listar(ftp: ftplib.FTP, pasta: str = "") -> list[str]:
    try:
        nomes = ftp.nlst(pasta) if pasta else ftp.nlst()
    except ftplib.error_perm:
        return []  # pasta vazia: alguns servidores respondem com erro
    nomes = (posixpath.basename(n.rstrip("/")) for n in nomes)
    return sorted(n for n in nomes if n not in (".", ".."))


def existe_pasta(ftp: ftplib.FTP, pasta: str) -> bool:
    atual = ftp.pwd()
    try:
        ftp.cwd(pasta)
        return True
    except ftplib.error_perm:
        return False
    finally:
        ftp.cwd(atual)


def escolher_pasta(ftp: ftplib.FTP, acao: str = "precisa ir") -> str:
    inicio = ftp.pwd()
    print(f"\nPasta inicial deste usuário de FTP: {inicio}")
    print("O que tem nela:", ", ".join(listar(ftp)) or "(vazia)")

    sugestao = inicio
    for candidata in (f"domains/{DOMINIO}/public_html", "public_html"):
        if existe_pasta(ftp, candidata):
            sugestao = posixpath.join(inicio, candidata)
            break

    print(f"\nO site {acao} na pasta pública do domínio {DOMINIO}.")
    print("Aperte Enter para aceitar a sugestão entre colchetes, ou digite outra pasta.")
    pasta = perguntar("Pasta de destino", sugestao)
    try:
        ftp.cwd(pasta)
    except ftplib.error_perm as erro:
        parar(f"Não consegui abrir a pasta {pasta} ({erro}). Nada foi enviado.")
    return ftp.pwd()


def conferir_destino(ftp: ftplib.FTP, pasta: str, arquivos: list[Path]) -> None:
    hoje = listar(ftp)
    print(f"\nHoje em {pasta}:", ", ".join(hoje) or "(vazia)")
    if "wp-config.php" in hoje:
        print("ATENÇÃO: esta pasta tem um WordPress. O site novo vai ficar por cima dele.")
        if not confirmar("Tem certeza de que é esta a pasta?", padrao=False):
            parar("Nada foi enviado.")
    if {"default.php", "index.php"} & set(hoje):
        print("Obs.: o index.html novo tem prioridade sobre default.php/index.php (o .htaccess garante isso).")
    total = sum(p.stat().st_size for p in arquivos)
    print(f"\nVou enviar {len(arquivos)} arquivos ({total / 1e6:.1f} MB) para {pasta}.")
    print("Arquivos com o mesmo nome serão substituídos. Nada será apagado.")
    if not confirmar("Enviar agora?"):
        parar("Nada foi enviado.")


NAO_EXISTE = -1


def tamanhos_da_pasta(ftp: ftplib.FTP, pasta: str) -> dict[str, int] | None:
    """Tamanho de cada arquivo de uma pasta do servidor (comando MLSD), ou None se não deu para listar assim."""
    try:
        return {nome: int(fatos["size"]) for nome, fatos in ftp.mlsd(pasta)
                if fatos.get("type", "").lower() == "file" and "size" in fatos}
    except (ftplib.Error, ValueError):
        return None


def tamanho_no_servidor(ftp: ftplib.FTP, nome: str) -> int | None:
    """Tamanho do arquivo no servidor; NAO_EXISTE se ele não está lá; None se o servidor não informa tamanhos."""
    try:
        # Listar uma pasta volta o FTP para o modo texto, e muitos servidores só informam tamanho em binário.
        ftp.voidcmd("TYPE I")
        return ftp.size(nome)
    except ftplib.error_perm:
        pass
    # A recusa pode ser "não existe" ou "não informo o tamanho": só conta como faltando se não aparece na pasta.
    pasta, arquivo = posixpath.split(nome)
    if arquivo in listar(ftp, pasta) or arquivo.startswith("."):
        return None  # muitos servidores escondem da lista os arquivos que começam com ponto (.htaccess)
    return NAO_EXISTE


def conferir(ftp: ftplib.FTP, arquivos: list[Path]) -> tuple[list[str], list[str], list[str]]:
    """Separa os arquivos do pacote em: faltando no servidor, diferentes do pacote e sem como conferir."""
    faltando, diferentes, sem_tamanho = [], [], []
    por_pasta: dict[str, dict[str, int] | None] = {}
    for p in arquivos:
        nome = p.relative_to(SITE).as_posix()
        pasta, arquivo = posixpath.split(nome)
        if pasta not in por_pasta:
            por_pasta[pasta] = tamanhos_da_pasta(ftp, pasta)
        tamanhos = por_pasta[pasta]
        if tamanhos is not None and arquivo in tamanhos:
            tamanho = tamanhos[arquivo]
        else:
            tamanho = tamanho_no_servidor(ftp, nome)  # a listagem pode esconder arquivos como .htaccess
        if tamanho == NAO_EXISTE:
            faltando.append(nome)
        elif tamanho is None:
            sem_tamanho.append(nome)
        elif tamanho != p.stat().st_size:
            diferentes.append(nome)
    return faltando, diferentes, sem_tamanho


def mostrar_lista(titulo: str, lista: list[str]) -> None:
    if lista:
        print(f"\n{titulo} ({len(lista)}):")
        for nome in lista[:15]:
            print("  -", nome)
        if len(lista) > 15:
            print(f"  ... e mais {len(lista) - 15}")


def resultado_da_conferencia(pasta: str, arquivos: list[Path], faltando: list[str], diferentes: list[str],
                             sem_tamanho: list[str]) -> None:
    """Mostra o resultado e encerra com erro se algo não bate."""
    mostrar_lista("Não estão no servidor", faltando)
    mostrar_lista("Estão diferentes do pacote atual", diferentes)
    mostrar_lista("O servidor não informou o tamanho", sem_tamanho)
    visiveis = {p.relative_to(SITE).as_posix() for p in arquivos if not p.name.startswith(".")}
    if visiveis <= set(faltando):
        parar(f"Nenhum arquivo do site está em {pasta}. Ou o envio foi para outra pasta, ou não foi feito.")
    if faltando or diferentes:
        parar("O site no servidor está incompleto ou desatualizado. Rode enviar_ftp.bat de novo para esta pasta.")
    if sem_tamanho:
        print(f"\nNenhum arquivo do pacote falta em {pasta}. "
              f"{len(arquivos) - len(sem_tamanho)} conferidos com o tamanho exato; "
              f"{len(sem_tamanho)} sem o tamanho, porque o servidor não informou.")
        return
    print(f"\nTudo certo: os {len(arquivos)} arquivos estão em {pasta}, iguais aos do pacote.")


def enviar(ftp: ftplib.FTP, arquivos: list[Path]) -> list[str]:
    for pasta in pastas_do_site(arquivos):
        try:
            ftp.mkd(pasta)
        except ftplib.error_perm:
            pass  # já existe

    falhas = []
    for i, p in enumerate(arquivos, 1):
        nome = p.relative_to(SITE).as_posix()
        print(f"[{i:3}/{len(arquivos)}] {nome}")
        try:
            with open(p, "rb") as f:
                ftp.storbinary(f"STOR {nome}", f)
        except (ftplib.Error, OSError) as erro:
            falhas.append(f"{nome} ({erro})")
            try:
                ftp.voidcmd("NOOP")
            except (ftplib.Error, OSError):
                restantes = [q.relative_to(SITE).as_posix() for q in arquivos[i:]]
                falhas.extend(f"{n} (conexão caiu antes)" for n in restantes)
                break
    return falhas


def simular() -> None:
    arquivos = arquivos_do_site()
    total = sum(p.stat().st_size for p in arquivos)
    print(f"Simulação: nada é enviado. Domínio: {DOMINIO}")
    print(f"{len(pastas_do_site(arquivos))} pastas e {len(arquivos)} arquivos ({total / 1e6:.1f} MB).")
    print("Primeiros:", ", ".join(p.relative_to(SITE).as_posix() for p in arquivos[:3]))
    print("Último:   ", arquivos[-1].relative_to(SITE).as_posix())


def main() -> None:
    if not (SITE / "index.html").exists():
        parar("Não achei publicar/site. Rode antes ferramentas/preparar_publicacao.bat.")
    if "--simular" in sys.argv:
        simular()
        return

    so_conferir = "--conferir" in sys.argv
    print(f"{'CONFERIR' if so_conferir else 'ENVIAR'} O SITE DA {NOME} {'EM' if so_conferir else 'PARA'} {DOMINIO}")
    print("Os dados ficam só nesta janela: nada é salvo.\n")
    servidor, porta = separar_servidor(perguntar("Servidor FTP (ex.: ftp://1.2.3.4)"))
    if not servidor:
        parar("Servidor em branco. Nada foi enviado.")
    usuario = perguntar("Usuário do FTP")
    senha = getpass.getpass("Senha do FTP (não aparece enquanto digita; para colar, botão direito): ")

    ftp = conectar(servidor, porta, usuario, senha)
    del senha
    try:
        if so_conferir:
            pasta = escolher_pasta(ftp, acao="deve estar")
            arquivos = arquivos_do_site()
            falhas = []
        else:
            pasta = escolher_pasta(ftp)
            arquivos = arquivos_do_site()
            conferir_destino(ftp, pasta, arquivos)
            falhas = enviar(ftp, arquivos)
        if not falhas:
            if so_conferir:
                print(f"\nConferindo {len(arquivos)} arquivos em {pasta} (nada será enviado nem apagado)...")
            else:
                print("\nConferindo o que chegou no servidor...")
            conferencia = conferir(ftp, arquivos)
    finally:
        try:
            ftp.quit()
        except (ftplib.Error, OSError):
            ftp.close()

    if falhas:
        print(f"\n{len(falhas)} arquivo(s) não foram enviados direito:")
        for f in falhas:
            print("  -", f)
        parar("Rode de novo: ele envia tudo outra vez por cima.")
    resultado_da_conferencia(pasta, arquivos, *conferencia)
    if not so_conferir:
        print(f"Falta ligar o domínio {DOMINIO} a este site no painel da hospedagem (ver publicar/COMO_PUBLICAR.txt).")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        parar("Cancelado. Nada mais foi enviado.")
