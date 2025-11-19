__pycache__/
venv/
data/
logs/
*.pyc
from dataclasses import dataclass, field, asdict
from typing import List
import datetime
import uuid

@dataclass
class Conta:
    numero: str
    agencia: str = "0001"
    saldo: float = 0.0
    limite_saque: float = 500.0
    saques_hoje: int = 0
    extrato: List[str] = field(default_factory=list)
    ultimo_saque_dia: str = ""

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        c = Conta(
            numero=d['numero'],
            agencia=d.get('agencia', "0001"),
            saldo=d.get('saldo', 0.0),
            limite_saque=d.get('limite_saque', 500.0),
            saques_hoje=d.get('saques_hoje', 0),
            extrato=d.get('extrato', []),
            ultimo_saque_dia=d.get('ultimo_saque_dia', "")
        )
        return c

    def registrar(self, descricao: str):
        ts = datetime.datetime.now().isoformat(sep=' ', timespec='seconds')
        self.extrato.append(f"{ts} - {descricao}")

    def reset_saques_diarios_se_necessario(self):
        hoje = datetime.date.today().isoformat()
        if self.ultimo_saque_dia != hoje:
            self.saques_hoje = 0
            self.ultimo_saque_dia = hoje

@dataclass
class Usuario:
    nome: str
    cpf: str
    senha_hash: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    contas: List[Conta] = field(default_factory=list)

    def to_dict(self):
        return {
            'nome': self.nome,
            'cpf': self.cpf,
            'senha_hash': self.senha_hash,
            'id': self.id,
            'contas': [c.to_dict() for c in self.contas]
        }

    @staticmethod
    def from_dict(d):
        u = Usuario(nome=d['nome'], cpf=d['cpf'], senha_hash=d['senha_hash'], id=d.get('id', str(uuid.uuid4())))
        u.contas = [Conta.from_dict(c) for c in d.get('contas', [])]
        return u
import json
from pathlib import Path

DATA_DIR = Path('data')
DATA_FILE = DATA_DIR / 'banco.json'

def ensure_data():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        with DATA_FILE.open('w', encoding='utf-8') as f:
            json.dump({'usuarios': []}, f, indent=2, ensure_ascii=False)

def carregar():
    ensure_data()
    with DATA_FILE.open('r', encoding='utf-8') as f:
        return json.load(f)

def salvar(dados):
    ensure_data()
    with DATA_FILE.open('w', encoding='utf-8') as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)
import hashlib
import os
import base64

def gerar_salt(n_bytes: int = 16) -> str:
    return base64.b64encode(os.urandom(n_bytes)).decode('utf-8')

def hash_senha(senha: str, salt: str) -> str:
    # retorna salt + $ + hash
    h = hashlib.sha256((salt + senha).encode('utf-8')).hexdigest()
    return f"{salt}${h}"

def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        salt, h = senha_hash.split('$', 1)
    except ValueError:
        return False
    return hash_senha(senha, salt) == senha_hash
from models import Usuario, Conta
from storage import carregar, salvar
from security import gerar_salt, hash_senha, verificar_senha
import logging
from pathlib import Path

LOG_DIR = Path('logs')
LOG_DIR.mkdir(exist_ok=True)
logging.basicConfig(filename=LOG_DIR / 'banco.log', level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class Banco:
    LIMITE_SAQUES_DIARIOS = 3

    def __init__(self):
        self.usuarios = []
        self._load()

    def _load(self):
        data = carregar()
        self.usuarios = [Usuario.from_dict(u) for u in data.get('usuarios', [])]

    def _save(self):
        salvar({'usuarios': [u.to_dict() for u in self.usuarios]})

    # Usuário
    def criar_usuario(self, nome: str, cpf: str, senha: str):
        if self.buscar_usuario_por_cpf(cpf):
            raise ValueError('CPF já cadastrado')
        salt = gerar_salt()
        senha_h = hash_senha(senha, salt)
        usuario = Usuario(nome=nome, cpf=cpf, senha_hash=senha_h)
        self.usuarios.append(usuario)
        self._save()
        logging.info(f"Usuário criado: {cpf}")
        return usuario

    def autenticar(self, cpf: str, senha: str):
        u = self.buscar_usuario_por_cpf(cpf)
        if not u:
            return None
        if verificar_senha(senha, u.senha_hash):
            return u
        return None

    def buscar_usuario_por_cpf(self, cpf: str):
        for u in self.usuarios:
            if u.cpf == cpf:
                return u
        return None

    # Conta
    def criar_conta(self, usuario: Usuario, agencia='0001'):
        numero = self._gerar_numero_conta()
        conta = Conta(numero=numero, agencia=agencia)
        usuario.contas.append(conta)
        self._save()
        logging.info(f"Conta criada: {numero} para {usuario.cpf}")
        return conta

    def _gerar_numero_conta(self):
        todos = []
        for u in self.usuarios:
            for c in u.contas:
                try:
                    todos.append(int(c.numero))
                except Exception:
                    pass
        proximo = (max(todos) + 1) if todos else 1001
        return str(proximo)

    def _encontrar_conta_global(self, numero_conta):
        for u in self.usuarios:
            for c in u.contas:
                if c.numero == numero_conta:
                    return u, c
        return None, None

    # Operações
    def depositar(self, usuario: Usuario, numero_conta: str, valor: float):
        conta = self._encontrar_conta_usuario(usuario, numero_conta)
        if valor <= 0:
            raise ValueError('Valor deve ser positivo')
        conta.saldo += valor
        conta.registrar(f"Depósito: +R$ {valor:.2f}. Saldo: R$ {conta.saldo:.2f}")
        self._save()
        logging.info(f"Depósito {valor} em {numero_conta} por {usuario.cpf}")

    def sacar(self, usuario: Usuario, numero_conta: str, valor: float):
        conta = self._encontrar_conta_usuario(usuario, numero_conta)
        if valor <= 0:
            raise ValueError('Valor deve ser positivo')
        conta.reset_saques_diarios_se_necessario()
        if valor > conta.saldo:
            raise ValueError('Saldo insuficiente')
        if valor > conta.limite_saque:
            raise ValueError(f'Valor acima do limite por saque: R$ {conta.limite_saque:.2f}')
        if conta.saques_hoje >= Banco.LIMITE_SAQUES_DIARIOS:
            raise ValueError('Número máximo de saques diários excedido')
        conta.saldo -= valor
        conta.saques_hoje += 1
        conta.registrar(f"Saque: -R$ {valor:.2f}. Saldo: R$ {conta.saldo:.2f}")
        self._save()
        logging.info(f"Saque {valor} em {numero_conta} por {usuario.cpf}")

    def transferir(self, usuario: Usuario, num_origem: str, num_destino: str, valor: float):
        origem = self._encontrar_conta_usuario(usuario, num_origem)
        if valor <= 0:
            raise ValueError('Valor deve ser positivo')
        if origem.saldo < valor:
            raise ValueError('Saldo insuficiente')
        usuario_dest, destino = self._encontrar_conta_global(num_destino)
        if not destino:
            raise ValueError('Conta destino não encontrada')
        origem.saldo -= valor
        destino.saldo += valor
        origem.registrar(f"Transferência para {destino.numero}: -R$ {valor:.2f}. Saldo: R$ {origem.saldo:.2f}")
        destino.registrar(f"Transferência recebida de {origem.numero}: +R$ {valor:.2f}. Saldo: R$ {destino.saldo:.2f}")
        self._save()
        logging.info(f"Transferência {valor} de {origem.numero} para {destino.numero}")

    def extrato(self, usuario: Usuario, numero_conta: str):
        conta = self._encontrar_conta_usuario(usuario, numero_conta)
        return conta.extrato, conta.saldo

    def _encontrar_conta_usuario(self, usuario: Usuario, numero_conta: str):
        for c in usuario.contas:
            if c.numero == numero_conta:
                return c
        raise ValueError('Conta não encontrada')
import getpass

def leia_texto(msg: str) -> str:
    return input(msg).strip()

def leia_float(msg: str) -> float:
    while True:
        s = input(msg).strip()
        try:
            return float(s.replace(',', '.'))
        except ValueError:
            print('Valor inválido. Tente novamente.')

def leia_senha(msg: str) -> str:
    try:
        return getpass.getpass(msg)
    except Exception:
        return input(msg)
from banco import Banco
from utils import leia_texto, leia_float, leia_senha

def main():
    banco = Banco()

    while True:
        print("\n=== Banco DIO - Menu Principal ===")
        print("1 - Criar usuário")
        print("2 - Criar conta")
        print("3 - Login")
        print("4 - Sair")
        opc = leia_texto("Escolha uma opção: ")

        if opc == "1":
            nome = leia_texto("Nome: ")
            cpf = leia_texto("CPF (somente números): ")
            senha = leia_senha("Senha: ")
            try:
                banco.criar_usuario(nome, cpf, senha)
                print("Usuário criado com sucesso!")
            except ValueError as e:
                print("Erro:", e)

        elif opc == "2":
            cpf = leia_texto("CPF do usuário: ")
            usuario = banco.buscar_usuario_por_cpf(cpf)
            if not usuario:
                print("Usuário não encontrado. Crie o usuário primeiro.")
                continue
            conta = banco.criar_conta(usuario)
            print(f"Conta criada! Agência: {conta.agencia} - Nº: {conta.numero}")

        elif opc == "3":
            cpf = leia_texto("CPF: ")
            senha = leia_senha("Senha: ")
            usuario = banco.autenticar(cpf, senha)
            if not usuario:
                print("CPF ou senha incorretos.")
                continue
            print(f"Bem-vindo, {usuario.nome}!")
            menu_usuario(banco, usuario)

        elif opc == "4":
            print("Saindo...")
            break
        else:
            print("Opção inválida.")

def menu_usuario(banco: Banco, usuario):
    while True:
        print("\n--- Área do usuário ---")
        print("1 - Ver contas")
        print("2 - Depositar")
        print("3 - Sacar")
        print("4 - Transferir")
        print("5 - Extrato")
        print("6 - Criar nova conta")
        print("7 - Logout")
        opc = leia_texto("Escolha: ")

        if opc == "1":
            if not usuario.contas:
                print("Nenhuma conta cadastrada.")
            for c in usuario.contas:
                print(f"Ag {c.agencia} | Conta {c.numero} | Saldo R$ {c.saldo:.2f}")

        elif opc == "2":
            num = leia_texto("Número da conta: ")
            valor = leia_float("Valor para depositar: R$ ")
            try:
                banco.depositar(usuario, num, valor)
                print("Depósito realizado com sucesso.")
            except Exception as e:
                print("Erro:", e)

        elif opc == "3":
            num = leia_texto("Número da conta: ")
            valor = leia_float("Valor para sacar: R$ ")
            try:
                banco.sacar(usuario, num, valor)
                print("Saque realizado com sucesso.")
            except Exception as e:
                print("Erro:", e)

        elif opc == "4":
            num = leia_texto("Número da sua conta (origem): ")
            num_dest = leia_texto("Número da conta destino: ")
            valor = leia_float("Valor para transferir: R$ ")
            try:
                banco.transferir(usuario, num, num_dest, valor)
                print("Transferência realizada com sucesso.")
            except Exception as e:
                print("Erro:", e)

        elif opc == "5":
            num = leia_texto("Número da conta para ver extrato: ")
            try:
                extrato, saldo = banco.extrato(usuario, num)
                print("\n--- EXTRATO ---")
                if not extrato:
                    print("Não foram realizadas movimentações.")
                else:
                    for linha in extrato:
                        print(linha)
                print(f"\nSaldo: R$ {saldo:.2f}")
                print("-----------------")
            except Exception as e:
                print("Erro:", e)

        elif opc == "6":
            conta = banco.criar_conta(usuario)
            print(f"Conta criada! Agência: {conta.agencia} - Nº: {conta.numero}")

        elif opc == "7":
            print("Logout...")
            break
        else:
            print("Opção inválida.")

if __name__ == "__main__":
    main()
