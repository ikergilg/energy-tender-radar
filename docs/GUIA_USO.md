# Guia de uso — AI Energy Tenders Pipeline

## Que hace este proyecto
Descarga automaticamente licitaciones energeticas europeas
de los ultimos 90 dias, las analiza con IA y las muestra
en un dashboard interactivo.

## Uso diario — opcion simple
Haz doble clic en `start_pipeline.bat`

El programa hara automaticamente:
1. Descargar licitaciones nuevas de TED Europa
2. Limpiar y normalizar los datos
3. Analizar cada licitacion con IA (score estrategico)
4. Guardar en base de datos
5. Abrir el dashboard en tu navegador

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

## Automatizacion en Windows
Para ejecutar automaticamente cada dia:
1. Abre "Programador de tareas" en Windows
2. Crear tarea basica
3. Desencadenador: Diariamente a las 07:00
4. Accion: Iniciar programa
5. Programa: ruta completa a start_pipeline.bat

## Fuente de datos
TED Europa (Tenders Electronic Daily)
https://ted.europa.eu
Licitaciones publicas oficiales de la Union Europea.

## Modelo de IA
Groq API. Modelo configurable con GROQ_MODEL en .env (por defecto openai/gpt-oss-120b).
Gratuito para uso de desarrollo y empresarial moderado.
