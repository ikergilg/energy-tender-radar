-- Consultas de analisis sobre pipeline.db (SQLite).
-- Tablas: tenders (una fila por licitacion) y pipeline_runs (una fila por ejecucion).
-- Cada consulta termina en punto y coma y solo lee datos.

-- 1. Calidad del dato: cuantas licitaciones hay y que porcentaje trae plazo y presupuesto
SELECT
    COUNT(*)                                          AS licitaciones,
    SUM(ai_analyzed)                                  AS analizadas_ia,
    COUNT(DISTINCT country)                           AS paises,
    ROUND(100.0 * SUM(deadline <> '') / COUNT(*), 1)  AS pct_con_plazo,
    ROUND(100.0 * COUNT(budget) / COUNT(*), 1)        AS pct_con_presupuesto
FROM tenders;

-- 2. Licitaciones por pais, con el score medio de las analizadas
SELECT
    country                            AS pais,
    COUNT(*)                           AS licitaciones,
    SUM(ai_analyzed)                   AS analizadas,
    ROUND(AVG(ai_strategic_score), 2)  AS score_medio
FROM tenders
GROUP BY country
ORDER BY licitaciones DESC
LIMIT 15;

-- 3. Tecnologias mas frecuentes (solo las que aparecen al menos 3 veces)
SELECT
    ai_technology                      AS tecnologia,
    COUNT(*)                           AS licitaciones,
    ROUND(AVG(ai_strategic_score), 2)  AS score_medio
FROM tenders
WHERE ai_analyzed = 1
GROUP BY ai_technology
HAVING COUNT(*) >= 3
ORDER BY licitaciones DESC;

-- 4. Reparto de scores, con el porcentaje sobre el total analizado
SELECT
    ai_strategic_score                                  AS score,
    COUNT(*)                                            AS licitaciones,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)  AS pct
FROM tenders
WHERE ai_analyzed = 1
GROUP BY ai_strategic_score
ORDER BY score DESC;

-- 5. Oportunidades abiertas: score 4 o 5 con el plazo todavia sin vencer
SELECT
    id,
    substr(COALESCE(ai_title_es, title), 1, 60)                    AS titulo,
    country                                                        AS pais,
    ai_technology                                                  AS tecnologia,
    ai_strategic_score                                             AS score,
    deadline                                                       AS plazo,
    CAST(julianday(deadline) - julianday(date('now')) AS INTEGER)  AS dias_restantes
FROM tenders
WHERE ai_strategic_score >= 4
  AND deadline >= date('now')
ORDER BY deadline, ai_strategic_score DESC
LIMIT 15;

-- 6. Presupuesto por moneda. Nunca se suman monedas distintas: 1 CZK no vale 1 EUR
SELECT
    currency            AS moneda,
    COUNT(*)            AS licitaciones,
    ROUND(SUM(budget))  AS total,
    ROUND(AVG(budget))  AS media,
    ROUND(MAX(budget))  AS maximo
FROM tenders
WHERE budget IS NOT NULL
GROUP BY currency
ORDER BY licitaciones DESC, moneda;

-- 7. Las 10 licitaciones en euros de mayor presupuesto
SELECT
    id,
    substr(COALESCE(ai_title_es, title), 1, 60)  AS titulo,
    country                                      AS pais,
    CAST(ROUND(budget) AS INTEGER)               AS presupuesto_eur,
    ai_strategic_score                           AS score
FROM tenders
WHERE currency = 'EUR'
ORDER BY budget DESC
LIMIT 10;

-- 8. La licitacion mejor puntuada de cada pais (funcion de ventana)
WITH ranking AS (
    SELECT
        country,
        COALESCE(ai_title_es, title)  AS titulo,
        ai_technology,
        ai_strategic_score,
        ROW_NUMBER() OVER (
            PARTITION BY country
            ORDER BY ai_strategic_score DESC, budget DESC, id
        ) AS puesto
    FROM tenders
    WHERE ai_analyzed = 1
)
SELECT
    country                 AS pais,
    ai_strategic_score      AS score,
    ai_technology           AS tecnologia,
    substr(titulo, 1, 60)   AS titulo
FROM ranking
WHERE puesto = 1
ORDER BY score DESC, pais;

-- 9. Urgencia de los plazos, en tramos
SELECT
    CASE
        WHEN deadline IS NULL OR deadline = ''    THEN '5. Sin plazo'
        WHEN deadline < date('now')               THEN '4. Vencida'
        WHEN deadline <= date('now', '+7 days')   THEN '1. Vence en 7 dias'
        WHEN deadline <= date('now', '+30 days')  THEN '2. Vence en 30 dias'
        ELSE '3. Mas de 30 dias'
    END       AS urgencia,
    COUNT(*)  AS licitaciones
FROM tenders
GROUP BY urgencia
ORDER BY urgencia;

-- 10. Organismos que mas licitan
SELECT
    substr(authority, 1, 50)  AS organismo,
    country                   AS pais,
    COUNT(*)                  AS licitaciones
FROM tenders
GROUP BY authority, country
HAVING COUNT(*) >= 2
ORDER BY licitaciones DESC, organismo
LIMIT 10;

-- 11. Licitaciones publicadas por mes
SELECT
    substr(publication_date, 1, 7)  AS mes,
    COUNT(*)                        AS licitaciones,
    SUM(ai_analyzed)                AS analizadas
FROM tenders
GROUP BY mes
ORDER BY mes;

-- 12. Historial de ejecuciones del pipeline
SELECT
    id,
    substr(started_at, 1, 16)        AS inicio_utc,
    status                           AS estado,
    raw_count                        AS descargadas,
    ai_count                         AS analizadas,
    ROUND(elapsed_secs / 60.0, 1)    AS minutos
FROM pipeline_runs
ORDER BY started_at;

-- 13. Licitaciones abiertas por tecnologia y alcance (hechos extraidos por IA)
SELECT
    e.technology  AS tecnologia,
    e.scope       AS alcance,
    COUNT(*)      AS licitaciones_abiertas
FROM tenders t
JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'))
GROUP BY e.technology, e.scope
ORDER BY licitaciones_abiertas DESC, tecnologia, alcance;

-- 14. Cobertura de la extraccion: de las licitaciones abiertas, cuantas tienen hechos
SELECT
    COUNT(*)                                                      AS abiertas,
    COUNT(e.tender_id)                                            AS con_extraccion,
    ROUND(100.0 * COUNT(e.tender_id) / MAX(COUNT(*), 1), 1)       AS pct_cobertura
FROM tenders t
LEFT JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'));
