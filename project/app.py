import sqlite3
import functools
from datetime import datetime
from flask import (
    Flask, g, request, redirect, url_for, session, 
    render_template_string, flash, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'your-secret-key-change-in-production'  # Required for session management

# ================= DATABASE SETUP =================
DATABASE = 'blog.db'

def get_db():
    """Get database connection."""
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row  # Access columns by name
        db.execute("PRAGMA foreign_keys = ON")  # Enforce foreign key constraints
    return db

def query_db(query, args=(), one=False):
    """Execute a query and return results."""
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    """Execute an INSERT/UPDATE/DELETE query."""
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    cur.close()
    return cur.lastrowid

def init_db():
    """Create database tables if they don't exist."""
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                author_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (author_id) REFERENCES users (id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                post_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (post_id) REFERENCES posts (id) ON DELETE CASCADE
            );
        ''')
        db.commit()

@app.teardown_appcontext
def close_connection(exception):
    """Close database connection at the end of request."""
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# ================= AUTHENTICATION HELPERS =================
def login_required(view):
    """Decorator to require login for routes."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return view(**kwargs)
    return wrapped_view

def get_current_user():
    """Return current logged-in user as dict or None."""
    if 'user_id' in session:
        user = query_db('SELECT id, username FROM users WHERE id = ?', 
                        (session['user_id'],), one=True)
        return dict(user) if user else None
    return None

# ================= BASE LAYOUT TEMPLATE =================
BASE_TEMPLATE = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{% block title %}Blog Platform{% endblock %}</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0-alpha1/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background: #f8f9fa; }
        .container { margin-top: 20px; }
        .card { margin-bottom: 20px; }
        .comment { border-left: 3px solid #0d6efd; margin-top: 15px; padding-left: 15px; }
        .delete-btn { color: red; cursor: pointer; font-size: 0.8rem; }
    </style>
</head>
<body>
    <nav class="navbar navbar-expand-lg navbar-dark bg-dark">
        <div class="container">
            <a class="navbar-brand" href="{{ url_for('index') }}">📝 BlogHub</a>
            <div class="navbar-nav ms-auto">
                {% if current_user %}
                    <span class="nav-link text-light">Hello, {{ current_user.username }}</span>
                    <a class="nav-link" href="{{ url_for('create_post') }}">New Post</a>
                    <a class="nav-link" href="{{ url_for('logout') }}">Logout</a>
                {% else %}
                    <a class="nav-link" href="{{ url_for('login') }}">Login</a>
                    <a class="nav-link" href="{{ url_for('register') }}">Register</a>
                {% endif %}
            </div>
        </div>
    </nav>
    <div class="container">
        {% with messages = get_flashed_messages(with_categories=true) %}
            {% if messages %}
                {% for category, message in messages %}
                    <div class="alert alert-{{ category if category != 'message' else 'info' }} alert-dismissible fade show" role="alert">
                        {{ message }}
                        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
                    </div>
                {% endfor %}
            {% endif %}
        {% endwith %}
        {% block content %}{% endblock %}
    </div>
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0-alpha1/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
'''

def render_with_template(template_content, **context):
    """Render a page using the base template and provided content block."""
    context['current_user'] = get_current_user()
    return render_template_string(BASE_TEMPLATE + template_content, **context)

# ================= FRONTEND ROUTES =================
@app.route('/')
def index():
    """Homepage: list all blog posts."""
    posts = query_db('''
        SELECT posts.*, users.username 
        FROM posts JOIN users ON posts.author_id = users.id 
        ORDER BY posts.created_at DESC
    ''')
    content = '''
        <h1 class="mb-4">All Blog Posts</h1>
        <div class="row">
            {% for post in posts %}
                <div class="col-md-6">
                    <div class="card">
                        <div class="card-body">
                            <h5 class="card-title">{{ post.title }}</h5>
                            <p class="card-text">{{ post.content[:150] }}{% if post.content|length > 150 %}...{% endif %}</p>
                            <p class="text-muted">By {{ post.username }} on {{ post.created_at[:10] }}</p>
                            <a href="{{ url_for('view_post', post_id=post.id) }}" class="btn btn-primary btn-sm">Read More</a>
                        </div>
                    </div>
                </div>
            {% else %}
                <p>No posts yet. Be the first to create one!</p>
            {% endfor %}
        </div>
    '''
    return render_with_template(content, posts=posts)

@app.route('/register', methods=['GET', 'POST'])
def register():
    """User registration."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        hashed = generate_password_hash(password)
        try:
            execute_db('INSERT INTO users (username, password_hash) VALUES (?, ?)', (username, hashed))
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Username already exists. Choose another.', 'danger')
    content = '''
        <div class="row justify-content-center">
            <div class="col-md-6">
                <h2>Register</h2>
                <form method="post">
                    <div class="mb-3">
                        <label>Username</label>
                        <input type="text" name="username" class="form-control" required>
                    </div>
                    <div class="mb-3">
                        <label>Password</label>
                        <input type="password" name="password" class="form-control" required>
                    </div>
                    <button type="submit" class="btn btn-primary">Register</button>
                    <a href="{{ url_for('login') }}" class="btn btn-link">Already have an account?</a>
                </form>
            </div>
        </div>
    '''
    return render_with_template(content)

@app.route('/login', methods=['GET', 'POST'])
def login():
    """User login."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = query_db('SELECT * FROM users WHERE username = ?', (username,), one=True)
        if user and check_password_hash(user['password_hash'], password):
            session.clear()
            session['user_id'] = user['id']
            flash(f'Welcome back, {username}!', 'success')
            return redirect(url_for('index'))
        flash('Invalid username or password.', 'danger')
    content = '''
        <div class="row justify-content-center">
            <div class="col-md-6">
                <h2>Login</h2>
                <form method="post">
                    <div class="mb-3">
                        <label>Username</label>
                        <input type="text" name="username" class="form-control" required>
                    </div>
                    <div class="mb-3">
                        <label>Password</label>
                        <input type="password" name="password" class="form-control" required>
                    </div>
                    <button type="submit" class="btn btn-primary">Login</button>
                    <a href="{{ url_for('register') }}" class="btn btn-link">Create account</a>
                </form>
            </div>
        </div>
    '''
    return render_with_template(content)

@app.route('/logout')
def logout():
    """Logout user."""
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/post/new', methods=['GET', 'POST'])
@login_required
def create_post():
    """Create a new blog post."""
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        user_id = session['user_id']
        execute_db('INSERT INTO posts (title, content, author_id) VALUES (?, ?, ?)', 
                   (title, content, user_id))
        flash('Post created successfully!', 'success')
        return redirect(url_for('index'))
    content = '''
        <h2>Create New Post</h2>
        <form method="post">
            <div class="mb-3">
                <label>Title</label>
                <input type="text" name="title" class="form-control" required>
            </div>
            <div class="mb-3">
                <label>Content</label>
                <textarea name="content" rows="8" class="form-control" required></textarea>
            </div>
            <button type="submit" class="btn btn-success">Publish</button>
            <a href="{{ url_for('index') }}" class="btn btn-secondary">Cancel</a>
        </form>
    '''
    return render_with_template(content)

@app.route('/post/<int:post_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_post(post_id):
    """Edit an existing post (author only)."""
    post = query_db('SELECT * FROM posts WHERE id = ?', (post_id,), one=True)
    if not post:
        flash('Post not found.', 'danger')
        return redirect(url_for('index'))
    if post['author_id'] != session['user_id']:
        flash('You are not authorized to edit this post.', 'danger')
        return redirect(url_for('view_post', post_id=post_id))
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        execute_db('UPDATE posts SET title = ?, content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                   (title, content, post_id))
        flash('Post updated!', 'success')
        return redirect(url_for('view_post', post_id=post_id))
    content = '''
        <h2>Edit Post</h2>
        <form method="post">
            <div class="mb-3">
                <label>Title</label>
                <input type="text" name="title" class="form-control" value="{{ post.title }}" required>
            </div>
            <div class="mb-3">
                <label>Content</label>
                <textarea name="content" rows="8" class="form-control" required>{{ post.content }}</textarea>
            </div>
            <button type="submit" class="btn btn-primary">Save Changes</button>
            <a href="{{ url_for('view_post', post_id=post.id) }}" class="btn btn-secondary">Cancel</a>
        </form>
    '''
    return render_with_template(content, post=post)

@app.route('/post/<int:post_id>/delete', methods=['POST'])
@login_required
def delete_post(post_id):
    """Delete a post (author only)."""
    post = query_db('SELECT author_id FROM posts WHERE id = ?', (post_id,), one=True)
    if not post:
        flash('Post not found.', 'danger')
        return redirect(url_for('index'))
    if post['author_id'] != session['user_id']:
        flash('Unauthorized.', 'danger')
        return redirect(url_for('view_post', post_id=post_id))
    execute_db('DELETE FROM posts WHERE id = ?', (post_id,))
    flash('Post deleted.', 'success')
    return redirect(url_for('index'))

@app.route('/post/<int:post_id>', methods=['GET', 'POST'])
def view_post(post_id):
    """View a single post with its comments. Handle new comment submission."""
    post = query_db('''
        SELECT posts.*, users.username 
        FROM posts JOIN users ON posts.author_id = users.id 
        WHERE posts.id = ?
    ''', (post_id,), one=True)
    if not post:
        flash('Post not found.', 'danger')
        return redirect(url_for('index'))
    
    # Handle comment submission
    if request.method == 'POST' and 'user_id' in session:
        comment_content = request.form.get('comment')
        if comment_content:
            execute_db('INSERT INTO comments (content, user_id, post_id) VALUES (?, ?, ?)',
                       (comment_content, session['user_id'], post_id))
            flash('Comment added!', 'success')
            return redirect(url_for('view_post', post_id=post_id))
    
    comments = query_db('''
        SELECT comments.*, users.username 
        FROM comments JOIN users ON comments.user_id = users.id 
        WHERE comments.post_id = ? 
        ORDER BY comments.created_at DESC
    ''', (post_id,))
    
    content = '''
        <div class="card">
            <div class="card-body">
                <h2>{{ post.title }}</h2>
                <p class="text-muted">By {{ post.username }} | {{ post.created_at[:10] }}</p>
                <p class="mt-3">{{ post.content|safe }}</p>
                {% if current_user and current_user.id == post.author_id %}
                    <div class="mt-3">
                        <a href="{{ url_for('edit_post', post_id=post.id) }}" class="btn btn-sm btn-warning">Edit</a>
                        <button type="button" class="btn btn-sm btn-danger" data-bs-toggle="modal" data-bs-target="#deleteModal">Delete</button>
                    </div>
                {% endif %}
            </div>
        </div>
        
        <!-- Delete confirmation modal -->
        <div class="modal fade" id="deleteModal" tabindex="-1">
            <div class="modal-dialog">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">Delete Post</h5>
                        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                    </div>
                    <div class="modal-body">Are you sure you want to delete "{{ post.title }}"? This action cannot be undone.</div>
                    <div class="modal-footer">
                        <form method="post" action="{{ url_for('delete_post', post_id=post.id) }}">
                            <button type="submit" class="btn btn-danger">Yes, Delete</button>
                            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                        </form>
                    </div>
                </div>
            </div>
        </div>
        
        <div class="mt-4">
            <h4>Comments ({{ comments|length }})</h4>
            {% if current_user %}
                <form method="post" class="mb-4">
                    <div class="mb-2">
                        <textarea name="comment" rows="2" class="form-control" placeholder="Write a comment..." required></textarea>
                    </div>
                    <button type="submit" class="btn btn-sm btn-primary">Post Comment</button>
                </form>
            {% else %}
                <p><a href="{{ url_for('login') }}">Login</a> to leave a comment.</p>
            {% endif %}
            
            {% for comment in comments %}
                <div class="comment">
                    <strong>{{ comment.username }}</strong> <span class="text-muted small">{{ comment.created_at[:10] }}</span>
                    <p class="mt-1 mb-1">{{ comment.content }}</p>
                    {% if current_user and (current_user.id == comment.user_id or current_user.id == post.author_id) %}
                        <form method="post" action="{{ url_for('delete_comment', comment_id=comment.id, post_id=post.id) }}" style="display:inline;">
                            <button type="submit" class="btn btn-link btn-sm p-0 delete-btn">🗑️ Delete</button>
                        </form>
                    {% endif %}
                </div>
            {% else %}
                <p>No comments yet. Be the first to comment!</p>
            {% endfor %}
        </div>
    '''
    return render_with_template(content, post=post, comments=comments)

@app.route('/comment/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    """Delete a comment (author or post author only)."""
    comment = query_db('SELECT user_id, post_id FROM comments WHERE id = ?', (comment_id,), one=True)
    if not comment:
        flash('Comment not found.', 'danger')
        return redirect(request.referrer or url_for('index'))
    post = query_db('SELECT author_id FROM posts WHERE id = ?', (comment['post_id'],), one=True)
    if session['user_id'] == comment['user_id'] or (post and session['user_id'] == post['author_id']):
        execute_db('DELETE FROM comments WHERE id = ?', (comment_id,))
        flash('Comment deleted.', 'success')
    else:
        flash('Not authorized.', 'danger')
    return redirect(url_for('view_post', post_id=comment['post_id']))

# ================= RESTful API ENDPOINTS =================
@app.route('/api/posts', methods=['GET'])
def api_posts():
    """GET all posts (public)."""
    posts = query_db('''
        SELECT posts.id, posts.title, posts.content, posts.created_at, users.username as author
        FROM posts JOIN users ON posts.author_id = users.id
        ORDER BY posts.created_at DESC
    ''')
    return jsonify([dict(post) for post in posts])

@app.route('/api/posts/<int:post_id>', methods=['GET'])
def api_post_detail(post_id):
    """GET single post with its comments."""
    post = query_db('''
        SELECT posts.id, posts.title, posts.content, posts.created_at, users.username as author
        FROM posts JOIN users ON posts.author_id = users.id
        WHERE posts.id = ?
    ''', (post_id,), one=True)
    if not post:
        return jsonify({'error': 'Post not found'}), 404
    comments = query_db('''
        SELECT comments.id, comments.content, comments.created_at, users.username as author
        FROM comments JOIN users ON comments.user_id = users.id
        WHERE comments.post_id = ?
        ORDER BY comments.created_at DESC
    ''', (post_id,))
    result = dict(post)
    result['comments'] = [dict(comment) for comment in comments]
    return jsonify(result)

@app.route('/api/comments', methods=['POST'])
@login_required
def api_create_comment():
    """POST a new comment (JSON only)."""
    data = request.get_json()
    if not data or 'content' not in data or 'post_id' not in data:
        return jsonify({'error': 'Missing content or post_id'}), 400
    post = query_db('SELECT id FROM posts WHERE id = ?', (data['post_id'],), one=True)
    if not post:
        return jsonify({'error': 'Post not found'}), 404
    comment_id = execute_db(
        'INSERT INTO comments (content, user_id, post_id) VALUES (?, ?, ?)',
        (data['content'], session['user_id'], data['post_id'])
    )
    new_comment = query_db('SELECT * FROM comments WHERE id = ?', (comment_id,), one=True)
    return jsonify(dict(new_comment)), 201

# ================= INITIALIZATION =================
if __name__ == '__main__':
    init_db()  # Create tables on first run
    app.run(debug=True, host='0.0.0.0', port=5000)