from waitress import serve
from flask import Flask, render_template, request, jsonify, send_from_directory, session
import json
import os
import uuid
from flask_cors import CORS
from roteirizador import calcular_rotas
from flask_pymongo import PyMongo
from bson.objectid import ObjectId
from datetime import datetime
import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import random
import bcrypt
from flask import request, redirect, flash
from flask_login import LoginManager, login_user, logout_user, login_required, UserMixin, current_user

app = Flask(__name__)
CORS(app)
# Dicionário para armazenar resultados temporários (em produção, use um banco de dados)

login_manager = LoginManager()
login_manager.login_view = 'login_usuario'  # Nome da função da rota de login
login_manager.init_app(app)


# Configura logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

resultados_cache = {}

# Configuração do MongoDB
# Para conexão local (MongoDB Community Server)
app.config["MONGO_URI"] = "mongodb://localhost:27017/roteirizador"
mongo = PyMongo(app)
try:
    mongo = PyMongo(app)
    db = mongo.db
    print("✅ Conexão com MongoDB estabelecida com sucesso!")
except Exception as e:
    print(f"❌ Erro ao conectar ao MongoDB: {e}")
    raise

# Coleções que vamos usar
db = mongo.db
entregas_collection = db.entregas
rotas_collection = db.rotas
usuarios_collection = db.usuarios

# No início da aplicação
entregas_collection.create_index([("criado_em", -1)])
rotas_collection.create_index([("entrega_id", 1)])

class Usuario(UserMixin):
    def __init__(self, usuario):
        self.id = str(usuario['_id'])
        self.nome = usuario.get('nome')
        self.email = usuario.get('email')

@login_manager.user_loader
def load_user(user_id):
    usuario = usuarios_collection.find_one({"_id": ObjectId(user_id)})
    return Usuario(usuario) if usuario else None

senha_plana = "Home001#"  # Defina aqui sua senha
senha_hash = bcrypt.hashpw(senha_plana.encode('utf-8'), bcrypt.gensalt())

# @app.before_first_request
def criar_admin():
    if not usuarios_collection.find_one({"email": "chiesquini@gmail.com"}):
        usuarios_collection.insert_one({
            "nome": "Administrador",
            "cidade": "Sistema",
            "estado": "SP",
            "email": "chiesquini@gmail.com",
            "telefone": "27992339630",
            "senha": senha_hash,
            "verificado": True,
            "codigo_confirmacao": "",
            "admin": True,
            "criado_em": datetime.utcnow()
        })
        print("✅ Admin criado: chiesquini@gmail.com")

@app.route('/admin')
def painel_admin():
    if 'usuario_id' not in session:
        return "Acesso não autorizado", 401

    usuario = usuarios_collection.find_one({"_id": ObjectId(session['usuario_id'])})
    if not usuario or not usuario.get('is_admin'):
        return "Acesso restrito ao administrador", 403

    return render_template('admin.html')

@app.route('/api/admin/usuarios')
def listar_usuarios():
    if 'usuario_id' not in session:
        return jsonify({"error": "Não autorizado"}), 401

    adm = usuarios_collection.find_one({"_id": ObjectId(session['usuario_id'])})
    if not adm or not adm.get('is_admin'):
        return jsonify({"error": "Acesso restrito"}), 403

    usuarios = list(usuarios_collection.find())
    for u in usuarios:
        u['_id'] = str(u['_id'])
        u['criado_em'] = u['criado_em'].strftime("%Y-%m-%d %H:%M")

    return jsonify(usuarios)

@app.route('/api/admin/rotas')
def listar_todas_rotas():
    if 'usuario_id' not in session:
        return jsonify({"error": "Não autorizado"}), 401

    adm = usuarios_collection.find_one({"_id": ObjectId(session['usuario_id'])})
    if not adm or not adm.get('is_admin'):
        return jsonify({"error": "Acesso restrito"}), 403

    rotas = list(rotas_collection.find().sort("calculado_em", -1).limit(100))
    for r in rotas:
        r['_id'] = str(r['_id'])
        r['entrega_id'] = str(r['entrega_id'])
        r['calculado_em'] = r['calculado_em'].strftime("%Y-%m-%d %H:%M")

    return jsonify(rotas)

@app.route('/')
def index():
    # Carrega os dados padrão do arquivo JSON
    with open('enderecos.json', encoding='utf-8') as f:
        dados_entregas = json.load(f)
    return render_template('index.html', entregas=dados_entregas['entregas'])

@app.route('/api/entregas', methods=['POST'])
def receber_entregas():
    try:
        if not request.is_json:
            return jsonify({"error": "Content-Type deve ser application/json"}), 400
        
        dados = request.get_json()
        
        # Validação básica
        if not dados or 'entregas' not in dados:
            return jsonify({"error": "Formato inválido"}), 400

        # Insere no MongoDB
        result = entregas_collection.insert_one({
            "entregas": dados['entregas'],
            "criado_em": datetime.utcnow(),
            "status": "pendente"
        })
        
        # Calcula as rotas (assíncrono seria melhor para produção)
        try:
            resultados = calcular_rotas(dados['entregas'])
            
            # Armazena os resultados
            rota_id = rotas_collection.insert_one({
                "entrega_id": result.inserted_id,
                "resultados": resultados,
                "calculado_em": datetime.utcnow()
            }).inserted_id
            
            # Atualiza status
            entregas_collection.update_one(
                {"_id": result.inserted_id},
                {"$set": {"status": "completo", "rota_id": rota_id}}
            )
            
            return jsonify({
                "message": "Roteirização concluída",
                "entrega_id": str(result.inserted_id),
                "rota_id": str(rota_id)
            }), 201
            
        except Exception as e:
            entregas_collection.update_one(
                {"_id": result.inserted_id},
                {"$set": {"status": "erro", "erro": str(e)}}
            )
            return jsonify({"error": str(e)}), 500
            
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/resultados/<id_rota>', methods=['GET'])
def obter_resultados(id_rota):
    try:
        # Verifica se é um ObjectId válido
        if not ObjectId.is_valid(id_rota):
            return jsonify({"error": "ID inválido"}), 400
            
        rota = rotas_collection.find_one({"_id": ObjectId(id_rota)})
        
        if not rota:
            return jsonify({"error": "Rota não encontrada"}), 404
            
        # Formata a resposta
        response = {
            "id": str(rota['_id']),
            "entrega_id": str(rota['entrega_id']),
            "calculado_em": rota['calculado_em'].strftime("%Y-%m-%d %H:%M:%S"),
            "resultados": rota['resultados']
        }
        
        return jsonify(response), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/calcular-rotas', methods=['POST'])
def calcular_rotas_endpoint():
    try:
        pedidos_selecionados = request.json.get('pedidos', [])
        
        # Filtra as entregas selecionadas
        with open('enderecos.json', encoding='utf-8') as f:
            dados_entregas = json.load(f)
        
        entregas_selecionadas = [
            entrega for entrega in dados_entregas['entregas'] 
            if str(entrega['pedido']) in pedidos_selecionados
        ]
        
        if not entregas_selecionadas:
            return jsonify({"error": "Nenhuma entrega selecionada"}), 400
        
        # Executa a roteirização
        resultados = calcular_rotas(entregas_selecionadas)
        
        return jsonify(resultados)
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/entregas', methods=['GET'])
def listar_entregas():
    try:
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 10))
        
        entregas = list(entregas_collection.find()
                       .sort("criado_em", -1)
                       .skip((page-1)*per_page)
                       .limit(per_page))
        
        # Converte ObjectId para string
        for entrega in entregas:
            entrega['_id'] = str(entrega['_id'])
            if 'rota_id' in entrega:
                entrega['rota_id'] = str(entrega['rota_id'])
        
        return jsonify({
            "entregas": entregas,
            "page": page,
            "per_page": per_page,
            "total": entregas_collection.count_documents({})
        }), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/mapas/<path:filename>')
def servir_mapa(filename):
    return send_from_directory('mapas', filename)

@app.route('/cadastro')
def cadastro():
    return render_template('cadastro.html')

@app.route('/login')
def tela_login():
    return render_template('login.html')

@app.route('/painel')
@login_required
def painel():
    if 'usuario_id' not in session:
        return "Acesso não autorizado. Faça login primeiro.", 401
    return render_template('painel.html', nome=current_user.nome)

@app.route('/logout')
@login_required
def logout():
    session.clear()
    logout_user()
    return redirect('/')

# @app.route('/painel')
# def painel():
#     if 'usuario_id' not in session:
#         return "Acesso não autorizado. Faça login primeiro.", 401
#     return render_template('painel.html', nome=session['usuario_nome'])

@app.route('/api/usuarios/entregas')
def listar_entregas_usuario():
    if 'usuario_id' not in session:
        return jsonify({"error": "Não autorizado"}), 401

    with open('enderecos.json', encoding='utf-8') as f:
        dados = json.load(f)

    return jsonify({"entregas": dados.get('entregas', [])})

@app.route('/api/usuarios/login', methods=['POST'])
def login_usuario():
    dados = request.json
    email = dados.get('email')
    senha = dados.get('senha')

    if not email or not senha:
        return jsonify({"error": "Email e senha são obrigatórios"}), 400

    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        return jsonify({"error": "Usuário não encontrado"}), 404

    if not usuario.get('verificado', False):
        return jsonify({"error": "Usuário ainda não confirmou o e-mail"}), 401

    senha_armazenada = usuario.get('senha')
    if not senha_armazenada:
        return jsonify({"error": "Senha não registrada"}), 500

    if not bcrypt.checkpw(senha.encode('utf-8'), senha_armazenada):
        return jsonify({"error": "Senha incorreta"}), 401

    return jsonify({
        "message": "Login bem-sucedido",
        "usuario": {
            "id": str(usuario['_id']),
            "nome": usuario['nome'],
            "email": usuario['email']
        }
    }), 200

def enviar_email_confirmacao(destinatario_email, codigo):
    remetente = "seuemail@gmail.com"  # seu e-mail Gmail
    senha_app = "sua_senha_de_app"    # senha de app gerada

    msg = MIMEMultipart()
    msg['From'] = remetente
    msg['To'] = destinatario_email
    msg['Subject'] = "Confirmação de Cadastro - Roteirizador"

    corpo = f"""
    Olá,

    Obrigado por se cadastrar no Roteirizador Inteligente!
    Seu código de verificação é: {codigo}

    Atenciosamente,
    Equipe Roteirizador
    """

    msg.attach(MIMEText(corpo, 'plain'))

    try:
        with smtplib.SMTP('smtp.gmail.com', 587) as servidor:
            servidor.starttls()
            servidor.login(remetente, senha_app)
            servidor.send_message(msg)
            print(f"✅ E-mail enviado para {destinatario_email}")
            return True
    except Exception as e:
        print(f"❌ Erro ao enviar e-mail: {e}")
        return False

@app.route('/api/usuarios/cadastro', methods=['POST'])
def cadastrar_usuario():
    dados = request.json
    campos = ['nome', 'cidade', 'estado', 'email', 'telefone', 'senha']
    
    # Verifica se todos os campos estão presentes
    if not all(campo in dados for campo in campos):
        return jsonify({"error": "Campos incompletos"}), 400

    # Verifica se o e-mail já está cadastrado
    if usuarios_collection.find_one({"email": dados['email']}):
        return jsonify({"error": "E-mail já cadastrado"}), 409

    # Criptografa a senha
    senha_criptografada = bcrypt.hashpw(dados['senha'].encode('utf-8'), bcrypt.gensalt())

    # Gera código de confirmação por e-mail
    codigo = str(random.randint(100000, 999999))

    # Monta o documento do usuário
    usuario = {
        "nome": dados['nome'],
        "cidade": dados['cidade'],
        "estado": dados['estado'],
        "email": dados['email'],
        "telefone": dados['telefone'],
        "senha": senha_criptografada,
        "verificado": False,
        "codigo_confirmacao": codigo,
        "criado_em": datetime.utcnow()
    }

    # Salva no banco
    result = usuarios_collection.insert_one(usuario)

    # Envia e-mail de confirmação
    sucesso = enviar_email_confirmacao(dados['email'], codigo)
    if not sucesso:
        return jsonify({"error": "Falha ao enviar e-mail"}), 500

    return jsonify({
        "message": "Código enviado para verificação",
        "usuario_id": str(result.inserted_id)
    }), 200

@app.route('/api/usuarios/validar-codigo', methods=['POST'])
def validar_codigo_usuario():
    dados = request.json
    if 'usuario_id' not in dados or 'codigo' not in dados:
        return jsonify({"error": "Dados inválidos"}), 400

    usuario = usuarios_collection.find_one({"_id": ObjectId(dados['usuario_id'])})
    if not usuario:
        return jsonify({"error": "Usuário não encontrado"}), 404

    if usuario.get('verificado'):
        return jsonify({"message": "Usuário já verificado"}), 200

    if usuario.get('codigo_confirmacao') == dados['codigo']:
        usuarios_collection.update_one(
            {"_id": ObjectId(dados['usuario_id'])},
            {"$set": {"verificado": True}, "$unset": {"codigo_confirmacao": ""}}
        )
        return jsonify({"message": "Cadastro confirmado com sucesso!"}), 200
    else:
        return jsonify({"error": "Código incorreto"}), 400
    
if __name__ == '__main__':
    criar_admin()  # executa antes do servidor iniciar
    if not os.path.exists('mapas'):
        os.makedirs('mapas')
    serve(app, host='0.0.0.0', port=5000)


# nawu tupu ibfh vwwm