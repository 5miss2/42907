import os
import logging
from logging.handlers import RotatingFileHandler
from flask import Flask, render_template, request
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from config import config, DevelopmentConfig, ProductionConfig

db = SQLAlchemy()
csrf = CSRFProtect()

def create_app(config_class=None):
    if config_class is None:
        env = os.environ.get('FLASK_ENV', 'development')
        config_class = config.get(env, DevelopmentConfig)
    
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    db.init_app(app)
    csrf.init_app(app)
    
    if not app.debug and not app.testing:
        setup_logging(app)
    
    from app.routes import main
    app.register_blueprint(main)
    
    register_error_handlers(app)
    
    with app.app_context():
        db.create_all()
    
    return app

def setup_logging(app):
    basedir = os.path.abspath(os.path.dirname(__file__))
    log_dir = os.path.join(os.path.dirname(basedir), 'logs')
    
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)
    
    file_handler = RotatingFileHandler(
        os.path.join(log_dir, 'app.log'),
        maxBytes=10240000,
        backupCount=10,
        encoding='utf-8'
    )
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
    ))
    file_handler.setLevel(logging.INFO)
    
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(
        '%(levelname)s: %(message)s'
    ))
    console_handler.setLevel(logging.DEBUG if app.debug else logging.INFO)
    
    app.logger.addHandler(file_handler)
    app.logger.addHandler(console_handler)
    app.logger.setLevel(logging.INFO)
    app.logger.info('Tool Rental System startup')

def register_error_handlers(app):
    
    @app.errorhandler(400)
    def bad_request(error):
        app.logger.warning(f'Bad Request: {request.url} - {error}')
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Bad Request', 'message': str(error)}, 400
        return render_template('errors/400.html', error=error), 400
    
    @app.errorhandler(403)
    def forbidden(error):
        app.logger.warning(f'Forbidden: {request.url}')
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Forbidden', 'message': 'Access denied'}, 403
        return render_template('errors/403.html'), 403
    
    @app.errorhandler(404)
    def page_not_found(error):
        app.logger.warning(f'Page not found: {request.url}')
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Not Found', 'message': 'Resource not found'}, 404
        return render_template('errors/404.html'), 404
    
    @app.errorhandler(405)
    def method_not_allowed(error):
        app.logger.warning(f'Method not allowed: {request.method} {request.url}')
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Method Not Allowed', 'message': f'Method {request.method} not allowed'}, 405
        return render_template('errors/405.html'), 405
    
    @app.errorhandler(500)
    def internal_server_error(error):
        app.logger.error(f'Server Error: {request.url} - {error}')
        db.session.rollback()
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Internal Server Error', 'message': 'An unexpected error occurred'}, 500
        return render_template('errors/500.html'), 500
    
    @app.errorhandler(Exception)
    def unhandled_exception(error):
        app.logger.error(f'Unhandled Exception: {request.url} - {str(error)}', exc_info=True)
        db.session.rollback()
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return {'error': 'Internal Server Error', 'message': str(error)}, 500
        return render_template('errors/500.html', error=str(error)), 500

from app import models
