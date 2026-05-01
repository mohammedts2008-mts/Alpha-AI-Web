from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_migrate import Migrate 
from werkzeug.security import generate_password_hash, check_password_hash
import os
from datetime import date
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_community.tools.tavily_search import TavilyAnswer
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.sqlite import SqliteSaver
import sqlite3

# تحميل متغيرات البيئة
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = 'alpha_secret_key_123' # سر الأمان
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///alpha_users.db'

# إعداد قاعدة البيانات والـ Migrate
db = SQLAlchemy(app)
migrate = Migrate(app, db)

# --- إعداد نظام تسجيل الدخول ---
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# --- جداول قاعدة البيانات ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    plan = db.Column(db.String(50), default='Free')
    message_count = db.Column(db.Integer, default=0)
    last_message_date = db.Column(db.Date, default=date.today)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- إعداد ذكاء Alpha ---
memory_conn = sqlite3.connect("alpha_memory.db", check_same_thread=False)
checkpointer = SqliteSaver(memory_conn)
llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0.7)
search_tool = TavilyAnswer(max_results=3)
agent_executor = create_react_agent(llm, [search_tool], checkpointer=checkpointer)

# --- المسارات (Routes) ---

@app.route('/')
@login_required
def home():
    return render_template('index.html', username=current_user.username, plan=current_user.plan)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect(url_for('home'))
        
        # لو البيانات غلط، هيرجع لصفحة اللوجن ويطلع تنبيه
        flash("خطأ في اسم المستخدم أو كلمة المرور")
        return render_template('login.html')
        
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        hashed_pw = generate_password_hash(request.form['password'], method='pbkdf2:sha256')
        new_user = User(username=request.form['username'], password=hashed_pw)
        try:
            db.session.add(new_user)
            db.session.commit()
            return redirect(url_for('login'))
        except:
            flash("اسم المستخدم موجود بالفعل")
            return render_template('register.html')
            
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/chat", methods=["POST"])
@login_required
def chat():
    user_msg = request.json.get("message")
    
    # التحقق من استهلاك الخطة المجانية
    if current_user.plan == 'Free':
        if current_user.last_message_date != date.today():
            current_user.message_count = 0
            current_user.last_message_date = date.today()
            db.session.commit()
            
        if current_user.message_count >= 10:
             return jsonify({
                 "response": "عفواً، استنفدت الـ 10 رسائل المجانية لليوم. ارتقِ للبرو!"
             })
             
        current_user.message_count += 1
        db.session.commit()

    config = {"configurable": {"thread_id": f"user_{current_user.id}"}}
    try:
        response = agent_executor.invoke({"messages": [("user", user_msg)]}, config=config)
        return jsonify({"response": response["messages"][-1].content})
    except Exception as e:
        return jsonify({"response": f"Error: {str(e)}"})

if __name__ == "__main__":
    app.run(debug=True)