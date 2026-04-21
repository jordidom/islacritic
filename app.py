import os
import uuid
from functools import wraps

import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "cambia_esto_en_produccion")

DB_CONFIG = {
    "host": os.getenv("MYSQLHOST", "localhost"),
    "port": int(os.getenv("MYSQLPORT", 3306)),
    "user": os.getenv("MYSQLUSER", "root"),
    "password": os.getenv("MYSQLPASSWORD", ""),
    "database": os.getenv("MYSQLDATABASE", "islacritic")
}

ITEM_UPLOAD_FOLDER = os.path.join("static", "uploads", "items")
AVATAR_UPLOAD_FOLDER = os.path.join("static", "uploads", "avatars")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

app.config["ITEM_UPLOAD_FOLDER"] = ITEM_UPLOAD_FOLDER
app.config["AVATAR_UPLOAD_FOLDER"] = AVATAR_UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

os.makedirs(app.config["ITEM_UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(app.config["AVATAR_UPLOAD_FOLDER"], exist_ok=True)


def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_file(file_storage, folder):
    if not file_storage or file_storage.filename == "":
        return None

    if not allowed_file(file_storage.filename):
        return None

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(folder, secure_filename(unique_name))
    file_storage.save(filepath)
    return filepath.replace("\\", "/")


def delete_file_if_exists(path):
    if path and os.path.exists(path):
        os.remove(path)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Debes iniciar sesión para acceder.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session or not session.get("is_admin"):
            flash("No tienes permisos para acceder.", "error")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated


@app.context_processor
def inject_helpers():
    notification_count = 0

    if session.get("user_id"):
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM notifications
                WHERE user_id = %s AND is_read = 0
            """, (session["user_id"],))
            row = cursor.fetchone()
            notification_count = row["total"] if row else 0
            cursor.close()
            conn.close()
        except Exception:
            notification_count = 0

    return {
        "range": range,
        "notification_count": notification_count
    }


@app.route("/")
def index():
    search = request.args.get("q", "").strip()
    genre_id = request.args.get("genre_id", "").strip()
    category = request.args.get("category", "").strip()

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    base_query = """
        SELECT
            i.*,
            g.name AS genre_name,
            ROUND(AVG(r.rating), 1) AS avg_rating,
            COUNT(r.id) AS total_reviews
        FROM items i
        LEFT JOIN genres g ON i.genre_id = g.id
        LEFT JOIN reviews r ON i.id = r.item_id
        WHERE 1=1
    """
    params = []

    if search:
        base_query += " AND (i.title LIKE %s OR i.description LIKE %s OR i.author_director LIKE %s) "
        like = f"%{search}%"
        params.extend([like, like, like])

    if genre_id.isdigit():
        base_query += " AND i.genre_id = %s "
        params.append(int(genre_id))

    if category in ["pelicula", "libro", "serie"]:
        base_query += " AND i.category = %s "
        params.append(category)

    query = base_query + " GROUP BY i.id ORDER BY i.created_at DESC LIMIT 12 "
    cursor.execute(query, params)
    featured_items = cursor.fetchall()

    cursor.execute("""
        SELECT
            i.*,
            g.name AS genre_name,
            ROUND(AVG(r.rating), 1) AS avg_rating,
            COUNT(r.id) AS total_reviews
        FROM items i
        LEFT JOIN genres g ON i.genre_id = g.id
        LEFT JOIN reviews r ON i.id = r.item_id
        GROUP BY i.id
        ORDER BY avg_rating DESC, total_reviews DESC, i.created_at DESC
        LIMIT 5
    """)
    carousel_items = cursor.fetchall()

    cursor.execute("SELECT id, name FROM genres ORDER BY name ASC")
    genres = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "index.html",
        featured_items=featured_items,
        carousel_items=carousel_items,
        genres=genres,
        search=search,
        selected_genre_id=genre_id,
        selected_category=category
    )


@app.route("/categoria/<category>")
def category_view(category):
    if category not in ["pelicula", "libro", "serie"]:
        flash("Categoría no válida.", "error")
        return redirect(url_for("index"))

    search = request.args.get("q", "").strip()
    genre_id = request.args.get("genre_id", "").strip()

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    query = """
        SELECT
            i.*,
            g.name AS genre_name,
            ROUND(AVG(r.rating), 1) AS avg_rating,
            COUNT(r.id) AS total_reviews
        FROM items i
        LEFT JOIN genres g ON i.genre_id = g.id
        LEFT JOIN reviews r ON i.id = r.item_id
        WHERE i.category = %s
    """
    params = [category]

    if search:
        query += " AND (i.title LIKE %s OR i.description LIKE %s OR i.author_director LIKE %s) "
        like = f"%{search}%"
        params.extend([like, like, like])

    if genre_id.isdigit():
        query += " AND i.genre_id = %s "
        params.append(int(genre_id))

    query += " GROUP BY i.id ORDER BY i.created_at DESC "
    cursor.execute(query, params)
    items = cursor.fetchall()

    cursor.execute("""
        SELECT DISTINCT g.id, g.name
        FROM items i
        JOIN genres g ON i.genre_id = g.id
        WHERE i.category = %s
        ORDER BY g.name ASC
    """, (category,))
    genres = cursor.fetchall()

    category_names = {
        "pelicula": "Películas",
        "libro": "Libros",
        "serie": "Series"
    }

    cursor.close()
    conn.close()

    return render_template(
        "category.html",
        items=items,
        category=category,
        category_name=category_names[category],
        genres=genres,
        search=search,
        selected_genre_id=genre_id
    )


@app.route("/item/<int:item_id>", methods=["GET", "POST"])
def item_detail(item_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        if "user_id" not in session:
            flash("Debes iniciar sesión para dejar una reseña.", "error")
            cursor.close()
            conn.close()
            return redirect(url_for("login"))

        rating = request.form.get("rating", "").strip()
        comment = request.form.get("comment", "").strip()

        if not rating.isdigit() or not (1 <= int(rating) <= 5):
            flash("La puntuación debe estar entre 1 y 5.", "error")
            return redirect(url_for("item_detail", item_id=item_id))

        cursor.execute("""
            SELECT id FROM reviews WHERE user_id = %s AND item_id = %s
        """, (session["user_id"], item_id))
        existing_review = cursor.fetchone()

        if existing_review:
            cursor.execute("""
                UPDATE reviews
                SET rating = %s, comment = %s
                WHERE id = %s
            """, (int(rating), comment, existing_review["id"]))
            flash("Tu reseña se ha actualizado.", "success")
        else:
            cursor.execute("""
                INSERT INTO reviews (user_id, item_id, rating, comment)
                VALUES (%s, %s, %s, %s)
            """, (session["user_id"], item_id, int(rating), comment))
            flash("Reseña publicada correctamente.", "success")

        conn.commit()
        cursor.close()
        conn.close()
        return redirect(url_for("item_detail", item_id=item_id))

    cursor.execute("""
        SELECT
            i.*,
            g.name AS genre_name,
            ROUND(AVG(r.rating), 1) AS avg_rating,
            COUNT(r.id) AS total_reviews
        FROM items i
        LEFT JOIN genres g ON i.genre_id = g.id
        LEFT JOIN reviews r ON i.id = r.item_id
        WHERE i.id = %s
        GROUP BY i.id
    """, (item_id,))
    item = cursor.fetchone()

    if not item:
        cursor.close()
        conn.close()
        flash("Contenido no encontrado.", "error")
        return redirect(url_for("index"))

    cursor.execute("""
        SELECT
            r.*,
            u.username,
            u.avatar,
            COUNT(rl.id) AS likes_count
        FROM reviews r
        JOIN users u ON r.user_id = u.id
        LEFT JOIN review_likes rl ON r.id = rl.review_id
        WHERE r.item_id = %s
        GROUP BY r.id
        ORDER BY r.updated_at DESC, r.created_at DESC
    """, (item_id,))
    reviews = cursor.fetchall()

    user_review = None
    is_favorite = False
    liked_review_ids = []

    if session.get("user_id"):
        cursor.execute("""
            SELECT * FROM reviews WHERE user_id = %s AND item_id = %s
        """, (session["user_id"], item_id))
        user_review = cursor.fetchone()

        cursor.execute("""
            SELECT id FROM favorites WHERE user_id = %s AND item_id = %s
        """, (session["user_id"], item_id))
        is_favorite = cursor.fetchone() is not None

        cursor.execute("""
            SELECT review_id FROM review_likes WHERE user_id = %s
        """, (session["user_id"],))
        liked_review_ids = [row["review_id"] for row in cursor.fetchall()]

    cursor.close()
    conn.close()

    return render_template(
        "detail.html",
        item=item,
        reviews=reviews,
        user_review=user_review,
        is_favorite=is_favorite,
        liked_review_ids=liked_review_ids
    )


@app.route("/review/<int:review_id>/delete", methods=["POST"])
@login_required
def delete_review(review_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM reviews WHERE id = %s", (review_id,))
    review = cursor.fetchone()

    if not review:
        cursor.close()
        conn.close()
        flash("Reseña no encontrada.", "error")
        return redirect(url_for("index"))

    if review["user_id"] != session["user_id"] and not session.get("is_admin"):
        cursor.close()
        conn.close()
        flash("No puedes borrar esta reseña.", "error")
        return redirect(url_for("item_detail", item_id=review["item_id"]))

    cursor.execute("DELETE FROM reviews WHERE id = %s", (review_id,))
    conn.commit()

    item_id = review["item_id"]
    cursor.close()
    conn.close()

    flash("Reseña eliminada.", "success")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/review/<int:review_id>/like", methods=["POST"])
@login_required
def toggle_review_like(review_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT id, item_id, user_id FROM reviews WHERE id = %s", (review_id,))
    review = cursor.fetchone()

    if not review:
        cursor.close()
        conn.close()
        flash("Reseña no encontrada.", "error")
        return redirect(url_for("index"))

    if review["user_id"] == session["user_id"]:
        cursor.close()
        conn.close()
        flash("No puedes dar like a tu propia reseña.", "error")
        return redirect(url_for("item_detail", item_id=review["item_id"]))

    cursor.execute("""
        SELECT id FROM review_likes WHERE user_id = %s AND review_id = %s
    """, (session["user_id"], review_id))
    existing_like = cursor.fetchone()

    if existing_like:
        cursor.execute("DELETE FROM review_likes WHERE id = %s", (existing_like["id"],))
        flash("Like quitado.", "success")
    else:
        cursor.execute("""
            INSERT INTO review_likes (user_id, review_id)
            VALUES (%s, %s)
        """, (session["user_id"], review_id))

        cursor.execute("SELECT username FROM users WHERE id = %s", (session["user_id"],))
        actor = cursor.fetchone()
        actor_name = actor["username"] if actor else "Alguien"

        cursor.execute("""
            INSERT INTO notifications (user_id, actor_user_id, type, content, related_review_id, related_item_id)
            VALUES (%s, %s, 'like_review', %s, %s, %s)
        """, (
            review["user_id"],
            session["user_id"],
            f"{actor_name} ha dado me gusta a tu reseña.",
            review_id,
            review["item_id"]
        ))

        flash("Like añadido.", "success")

    conn.commit()
    cursor.close()
    conn.close()

    return redirect(url_for("item_detail", item_id=review["item_id"]))


@app.route("/favorite/toggle/<int:item_id>", methods=["POST"])
@login_required
def toggle_favorite(item_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id FROM favorites WHERE user_id = %s AND item_id = %s
    """, (session["user_id"], item_id))
    favorite = cursor.fetchone()

    if favorite:
        cursor.execute("DELETE FROM favorites WHERE id = %s", (favorite["id"],))
        flash("Eliminado de favoritos.", "success")
    else:
        cursor.execute("""
            INSERT INTO favorites (user_id, item_id)
            VALUES (%s, %s)
        """, (session["user_id"], item_id))
        flash("Añadido a favoritos.", "success")

    conn.commit()
    cursor.close()
    conn.close()

    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/perfil/<username>")
def profile(username):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id, username, email, bio, avatar, created_at
        FROM users
        WHERE username = %s
    """, (username,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        flash("Usuario no encontrado.", "error")
        return redirect(url_for("index"))

    cursor.execute("""
        SELECT
            r.id,
            r.rating,
            r.comment,
            r.created_at,
            r.updated_at,
            i.id AS item_id,
            i.title,
            i.category,
            i.cover_image,
            COUNT(rl.id) AS likes_count
        FROM reviews r
        JOIN items i ON r.item_id = i.id
        LEFT JOIN review_likes rl ON rl.review_id = r.id
        WHERE r.user_id = %s
        GROUP BY r.id
        ORDER BY r.updated_at DESC, r.created_at DESC
    """, (user["id"],))
    reviews = cursor.fetchall()

    cursor.execute("""
        SELECT
            i.id,
            i.title,
            i.category,
            g.name AS genre_name,
            i.cover_image
        FROM favorites f
        JOIN items i ON f.item_id = i.id
        LEFT JOIN genres g ON i.genre_id = g.id
        WHERE f.user_id = %s
        ORDER BY f.created_at DESC
    """, (user["id"],))
    favorites = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("profile.html", profile_user=user, reviews=reviews, favorites=favorites)


@app.route("/perfil/editar", methods=["GET", "POST"])
@login_required
def edit_profile():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM users WHERE id = %s", (session["user_id"],))
    user = cursor.fetchone()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        bio = request.form.get("bio", "").strip()
        avatar = request.files.get("avatar")

        if not username:
            cursor.close()
            conn.close()
            flash("El nombre de usuario es obligatorio.", "error")
            return redirect(url_for("edit_profile"))

        avatar_path = user["avatar"]

        if avatar and avatar.filename:
            new_avatar_path = save_uploaded_file(avatar, app.config["AVATAR_UPLOAD_FOLDER"])
            if not new_avatar_path:
                cursor.close()
                conn.close()
                flash("Formato de avatar no válido.", "error")
                return redirect(url_for("edit_profile"))

            if user["avatar"]:
                delete_file_if_exists(user["avatar"])
            avatar_path = new_avatar_path

        try:
            cursor2 = conn.cursor()
            cursor2.execute("""
                UPDATE users
                SET username = %s, bio = %s, avatar = %s
                WHERE id = %s
            """, (username, bio or None, avatar_path, session["user_id"]))
            conn.commit()
            cursor2.close()

            session["username"] = username

            cursor.close()
            conn.close()

            flash("Perfil actualizado correctamente.", "success")
            return redirect(url_for("profile", username=username))
        except mysql.connector.Error:
            cursor.close()
            conn.close()
            flash("Ese nombre de usuario ya está en uso.", "error")
            return redirect(url_for("edit_profile"))

    cursor.close()
    conn.close()
    return render_template("edit_profile.html", user=user)


@app.route("/perfil/cambiar-password", methods=["POST"])
@login_required
def change_password():
    current_password = request.form.get("current_password", "").strip()
    new_password = request.form.get("new_password", "").strip()
    confirm_password = request.form.get("confirm_password", "").strip()

    if not current_password or not new_password or not confirm_password:
        flash("Completa todos los campos de contraseña.", "error")
        return redirect(url_for("edit_profile"))

    if len(new_password) < 6:
        flash("La nueva contraseña debe tener al menos 6 caracteres.", "error")
        return redirect(url_for("edit_profile"))

    if new_password != confirm_password:
        flash("La confirmación de contraseña no coincide.", "error")
        return redirect(url_for("edit_profile"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT password FROM users WHERE id = %s", (session["user_id"],))
    user = cursor.fetchone()

    if not user or not check_password_hash(user["password"], current_password):
        cursor.close()
        conn.close()
        flash("La contraseña actual no es correcta.", "error")
        return redirect(url_for("edit_profile"))

    new_hash = generate_password_hash(new_password)
    cursor2 = conn.cursor()
    cursor2.execute("""
        UPDATE users
        SET password = %s
        WHERE id = %s
    """, (new_hash, session["user_id"]))
    conn.commit()
    cursor2.close()
    cursor.close()
    conn.close()

    flash("Contraseña actualizada correctamente.", "success")
    return redirect(url_for("edit_profile"))


@app.route("/notificaciones")
@login_required
def notifications():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            n.*,
            u.username AS actor_username
        FROM notifications n
        LEFT JOIN users u ON n.actor_user_id = u.id
        WHERE n.user_id = %s
        ORDER BY n.created_at DESC
    """, (session["user_id"],))
    notifications_list = cursor.fetchall()

    cursor.execute("""
        UPDATE notifications
        SET is_read = 1
        WHERE user_id = %s AND is_read = 0
    """, (session["user_id"],))
    conn.commit()

    cursor.close()
    conn.close()

    return render_template("notifications.html", notifications=notifications_list)


@app.route("/admin/estadisticas")
@admin_required
def admin_stats():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT COUNT(*) AS total FROM users")
    total_users = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) AS total FROM items")
    total_items = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) AS total FROM reviews")
    total_reviews = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) AS total FROM favorites")
    total_favorites = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) AS total FROM review_likes")
    total_review_likes = cursor.fetchone()["total"]

    cursor.execute("""
        SELECT category, COUNT(*) AS total
        FROM items
        GROUP BY category
        ORDER BY total DESC
    """)
    items_by_category = cursor.fetchall()

    cursor.execute("""
        SELECT
            g.name AS genre_name,
            COUNT(i.id) AS total
        FROM genres g
        LEFT JOIN items i ON i.genre_id = g.id
        GROUP BY g.id
        ORDER BY total DESC, g.name ASC
        LIMIT 10
    """)
    top_genres = cursor.fetchall()

    cursor.execute("""
        SELECT
            i.id,
            i.title,
            i.category,
            COUNT(r.id) AS total_reviews,
            ROUND(AVG(r.rating), 1) AS avg_rating
        FROM items i
        LEFT JOIN reviews r ON i.id = r.item_id
        GROUP BY i.id
        ORDER BY total_reviews DESC, avg_rating DESC
        LIMIT 10
    """)
    most_reviewed_items = cursor.fetchall()

    cursor.execute("""
        SELECT
            u.username,
            COUNT(r.id) AS total_reviews
        FROM users u
        LEFT JOIN reviews r ON u.id = r.user_id
        GROUP BY u.id
        ORDER BY total_reviews DESC, u.username ASC
        LIMIT 10
    """)
    top_reviewers = cursor.fetchall()

    cursor.execute("""
        SELECT
            u.username,
            COUNT(rl.id) AS total_likes_received
        FROM users u
        LEFT JOIN reviews r ON u.id = r.user_id
        LEFT JOIN review_likes rl ON r.id = rl.review_id
        GROUP BY u.id
        ORDER BY total_likes_received DESC, u.username ASC
        LIMIT 10
    """)
    most_liked_users = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "admin_stats.html",
        total_users=total_users,
        total_items=total_items,
        total_reviews=total_reviews,
        total_favorites=total_favorites,
        total_review_likes=total_review_likes,
        items_by_category=items_by_category,
        top_genres=top_genres,
        most_reviewed_items=most_reviewed_items,
        top_reviewers=top_reviewers,
        most_liked_users=most_liked_users
    )


@app.route("/admin/items")
@admin_required
def admin_items():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            i.*,
            g.name AS genre_name,
            ROUND(AVG(r.rating), 1) AS avg_rating,
            COUNT(r.id) AS total_reviews
        FROM items i
        LEFT JOIN genres g ON i.genre_id = g.id
        LEFT JOIN reviews r ON i.id = r.item_id
        GROUP BY i.id
        ORDER BY i.created_at DESC
    """)
    items = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template("admin_items.html", items=items)


@app.route("/admin/items/add", methods=["GET", "POST"])
@admin_required
def admin_add_item():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT id, name FROM genres ORDER BY name ASC")
    genres = cursor.fetchall()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        genre_id = request.form.get("genre_id", "").strip()
        author_director = request.form.get("author_director", "").strip()
        year_release = request.form.get("year_release", "").strip()
        description = request.form.get("description", "").strip()
        image = request.files.get("cover_image")

        if not title or category not in ["pelicula", "libro", "serie"]:
            cursor.close()
            conn.close()
            flash("Título y categoría válidos son obligatorios.", "error")
            return redirect(url_for("admin_add_item"))

        image_path = save_uploaded_file(image, app.config["ITEM_UPLOAD_FOLDER"])
        if image and image.filename and not image_path:
            cursor.close()
            conn.close()
            flash("Formato de imagen no válido.", "error")
            return redirect(url_for("admin_add_item"))

        cursor2 = conn.cursor()
        cursor2.execute("""
            INSERT INTO items (title, category, genre_id, description, author_director, year_release, cover_image)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            title,
            category,
            int(genre_id) if genre_id.isdigit() else None,
            description,
            author_director or None,
            int(year_release) if year_release else None,
            image_path
        ))
        conn.commit()
        cursor2.close()
        cursor.close()
        conn.close()

        flash("Contenido añadido correctamente.", "success")
        return redirect(url_for("admin_items"))

    cursor.close()
    conn.close()
    return render_template("admin_item_form.html", item=None, genres=genres)


@app.route("/admin/items/edit/<int:item_id>", methods=["GET", "POST"])
@admin_required
def admin_edit_item(item_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM items WHERE id = %s", (item_id,))
    item = cursor.fetchone()

    if not item:
        cursor.close()
        conn.close()
        flash("Contenido no encontrado.", "error")
        return redirect(url_for("admin_items"))

    cursor.execute("SELECT id, name FROM genres ORDER BY name ASC")
    genres = cursor.fetchall()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        genre_id = request.form.get("genre_id", "").strip()
        author_director = request.form.get("author_director", "").strip()
        year_release = request.form.get("year_release", "").strip()
        description = request.form.get("description", "").strip()
        image = request.files.get("cover_image")

        image_path = item["cover_image"]

        if image and image.filename:
            new_image_path = save_uploaded_file(image, app.config["ITEM_UPLOAD_FOLDER"])
            if not new_image_path:
                cursor.close()
                conn.close()
                flash("Formato de imagen no válido.", "error")
                return redirect(url_for("admin_edit_item", item_id=item_id))
            if item["cover_image"]:
                delete_file_if_exists(item["cover_image"])
            image_path = new_image_path

        cursor2 = conn.cursor()
        cursor2.execute("""
            UPDATE items
            SET title = %s,
                category = %s,
                genre_id = %s,
                description = %s,
                author_director = %s,
                year_release = %s,
                cover_image = %s
            WHERE id = %s
        """, (
            title,
            category,
            int(genre_id) if genre_id.isdigit() else None,
            description,
            author_director or None,
            int(year_release) if year_release else None,
            image_path,
            item_id
        ))
        conn.commit()
        cursor2.close()
        cursor.close()
        conn.close()

        flash("Contenido actualizado.", "success")
        return redirect(url_for("admin_items"))

    cursor.close()
    conn.close()
    return render_template("admin_item_form.html", item=item, genres=genres)


@app.route("/admin/items/delete/<int:item_id>", methods=["POST"])
@admin_required
def admin_delete_item(item_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT cover_image FROM items WHERE id = %s", (item_id,))
    item = cursor.fetchone()

    if not item:
        cursor.close()
        conn.close()
        flash("Contenido no encontrado.", "error")
        return redirect(url_for("admin_items"))

    if item["cover_image"]:
        delete_file_if_exists(item["cover_image"])

    cursor2 = conn.cursor()
    cursor2.execute("DELETE FROM items WHERE id = %s", (item_id,))
    conn.commit()
    cursor2.close()
    cursor.close()
    conn.close()

    flash("Contenido eliminado.", "success")
    return redirect(url_for("admin_items"))


@app.route("/admin/generos")
@admin_required
def admin_genres():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            g.*,
            COUNT(i.id) AS total_items
        FROM genres g
        LEFT JOIN items i ON i.genre_id = g.id
        GROUP BY g.id
        ORDER BY g.name ASC
    """)
    genres = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template("admin_genres.html", genres=genres)


@app.route("/admin/generos/add", methods=["POST"])
@admin_required
def admin_add_genre():
    name = request.form.get("name", "").strip()

    if not name:
        flash("El nombre del género es obligatorio.", "error")
        return redirect(url_for("admin_genres"))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO genres (name) VALUES (%s)", (name,))
        conn.commit()
        cursor.close()
        conn.close()
        flash("Género añadido correctamente.", "success")
    except mysql.connector.Error:
        flash("Ese género ya existe o no se pudo guardar.", "error")

    return redirect(url_for("admin_genres"))


@app.route("/admin/generos/edit/<int:genre_id>", methods=["POST"])
@admin_required
def admin_edit_genre(genre_id):
    name = request.form.get("name", "").strip()

    if not name:
        flash("El nombre del género es obligatorio.", "error")
        return redirect(url_for("admin_genres"))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE genres
            SET name = %s
            WHERE id = %s
        """, (name, genre_id))
        conn.commit()
        cursor.close()
        conn.close()
        flash("Género actualizado.", "success")
    except mysql.connector.Error:
        flash("No se pudo actualizar el género.", "error")

    return redirect(url_for("admin_genres"))


@app.route("/admin/generos/delete/<int:genre_id>", methods=["POST"])
@admin_required
def admin_delete_genre(genre_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT COUNT(*) AS total FROM items WHERE genre_id = %s", (genre_id,))
    usage = cursor.fetchone()

    if usage and usage["total"] > 0:
        cursor.close()
        conn.close()
        flash("No puedes borrar este género porque está siendo usado por contenido.", "error")
        return redirect(url_for("admin_genres"))

    cursor2 = conn.cursor()
    cursor2.execute("DELETE FROM genres WHERE id = %s", (genre_id,))
    conn.commit()
    cursor2.close()
    cursor.close()
    conn.close()

    flash("Género eliminado.", "success")
    return redirect(url_for("admin_genres"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        if not username or not email or not password:
            flash("Completa todos los campos.", "error")
            return redirect(url_for("register"))

        if len(password) < 6:
            flash("La contraseña debe tener al menos 6 caracteres.", "error")
            return redirect(url_for("register"))

        hashed = generate_password_hash(password)

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO users (username, email, password)
                VALUES (%s, %s, %s)
            """, (username, email, hashed))
            conn.commit()
            cursor.close()
            conn.close()
            flash("Cuenta creada correctamente.", "success")
            return redirect(url_for("login"))
        except mysql.connector.Error:
            flash("No se pudo registrar. El usuario o email ya existe.", "error")
            return redirect(url_for("register"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["is_admin"] = bool(user["is_admin"])
            flash("Sesión iniciada correctamente.", "success")
            return redirect(url_for("index"))

        flash("Correo o contraseña incorrectos.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Sesión cerrada.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)