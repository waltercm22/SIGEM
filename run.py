from waitress import serve
from app import create_app


if __name__ == "__main__":

    app = create_app()

    print("=" * 60, flush=True)
    print("SIGEM - SISTEMA INTELIGENTE DE GESTION MUNICIPAL")
    print("=" * 60)

    print("Servidor: Waitress")
    print("Host: 127.0.0.1")
    print("Puerto: 8000")
    print("Modo depuracion: Desactivado")

    print("\nSistema web:")
    print("http://127.0.0.1:8000/")

    print("\nEstado del servidor:")
    print("http://127.0.0.1:8000/health")

    print("\nPresiona Ctrl + C para detener el servidor.")
    print("=" * 60, flush=True)

    serve(app, host="127.0.0.1", port=8000)