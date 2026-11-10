# Guia de uso — AI Energy Tenders Pipeline

## Que hace este proyecto
Descarga automaticamente licitaciones energeticas europeas
de los ultimos 90 dias, las analiza con IA y las muestra
en un dashboard interactivo.

## Uso diario — opcion simple
1. Haz doble clic en `start_pipeline.bat`. Arranca el dashboard;
   abre http://localhost:8501 en el navegador.
2. Pulsa "Actualizar datos" en el dashboard. Lanza el pipeline, que:
   1. Descarga licitaciones nuevas de TED Europa
   2. Limpia y normaliza los datos
   3. Analiza con IA las que aun no estan analizadas (score estrategico)
   4. Guarda en base de datos
   Si ya hay una ejecucion en curso, no se lanza otra.

El `.bat` por si solo NO descarga ni analiza: solo abre el dashboard.

## Uso avanzado — desde terminal
Activar entorno:
    venv\Scripts\activate

Solo pipeline de datos:
    python run_pipeline.py

Solo dashboard:
    python src\dashboard\app.py

Ejecutar todos los tests:
    python -m pytest tests/ -v

Exportar a CSV para Power BI (data/export/licitaciones_powerbi.csv):
    python export_powerbi.py

Consultas de analisis listas para usar: sql/consultas.sql
(se pueden abrir con DB Browser for SQLite sobre pipeline.db)

## Parametros configurables
En run_pipeline.py puedes ajustar:
- max_pages: paginas de TED a descargar (1 pagina = 100 licitaciones, las mas recientes primero)
- page_size: licitaciones por pagina (parametro de TedFetcher, por defecto 100)
- max_ai_items: cuantas licitaciones analizar con IA por ejecucion
- days_back: ventana de dias hacia atras (por defecto 90)

## Automatizacion en Windows (no configurada todavia)
Hoy el pipeline solo se ejecuta a mano. Para ejecutarlo cada dia:
1. Abre "Programador de tareas" en Windows
2. Crear tarea basica
3. Desencadenador: Diariamente a las 07:00
4. Accion: Iniciar programa
5. Programa: ruta completa a venv\Scripts\python.exe
6. Argumentos: run_pipeline.py
7. Iniciar en: ruta completa de la carpeta del proyecto

No apuntes la tarea a start_pipeline.bat: ese archivo solo abre el
dashboard y se queda esperando.
Con el plan gratuito de Groq caben unos 100 analisis al dia, asi que
una ejecucion diaria es suficiente.

## Fuente de datos
TED Europa (Tenders Electronic Daily)
https://ted.europa.eu
Licitaciones publicas oficiales de la Union Europea.

## Modelo de IA
Groq API. Modelo configurable con GROQ_MODEL en .env (por defecto openai/gpt-oss-120b).
Gratuito para uso de desarrollo y empresarial moderado.
