-- Consultas de analisis sobre pipeline.db (SQLite).
-- Tablas:
--   tenders        una fila por licitacion, con los datos de TED
--   extractions    los hechos que extrae la IA (tecnologia, alcance), por version de prompt
--   pipeline_runs  una fila por ejecucion del pipeline
-- "Abierta" significa: anuncio de licitacion con el plazo vacio o sin vencer.
-- El score no esta aqui: se calcula al leer, para el perfil de empresa elegido.
-- Cada consulta termina en punto y coma y solo lee datos.

-- 1. Calidad del dato: cuantas licitaciones hay y cuantas traen plazo e importe en euros
SELECT
    COUNT(*)                                              AS licitaciones,
    COUNT(DISTINCT country)                               AS paises,
    ROUND(100.0 * SUM(deadline <> '') / COUNT(*), 1)      AS pct_con_plazo,
    ROUND(100.0 * COUNT(budget) / COUNT(*), 1)            AS pct_con_presupuesto,
    ROUND(100.0 * COUNT(budget_eur) / COUNT(*), 1)        AS pct_con_euros
FROM tenders;

-- 2. Licitaciones abiertas por pais, y cuantas tienen ya los hechos extraidos
SELECT
    t.country            AS pais,
    COUNT(*)             AS abiertas_del_pais,
    COUNT(e.tender_id)   AS con_extraccion
FROM tenders t
LEFT JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'))
GROUP BY t.country
ORDER BY abiertas_del_pais DESC, pais
LIMIT 15;

-- 3. Licitaciones abiertas por tecnologia y alcance (hechos extraidos por IA)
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

-- 4. Cobertura de la extraccion: de las licitaciones abiertas, cuantas tienen hechos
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

-- 5. Obras fotovoltaicas abiertas, por orden de plazo
SELECT
    t.id,
    substr(COALESCE(NULLIF(e.title_es, ''), t.title), 1, 60)           AS titulo,
    t.country                                                          AS pais,
    CAST(ROUND(t.budget_eur) AS INTEGER)                               AS importe_eur,
    t.deadline                                                         AS plazo,
    CAST(julianday(t.deadline) - julianday(date('now')) AS INTEGER)    AS dias_restantes
FROM tenders t
JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND t.deadline >= date('now')
  AND e.technology = 'solar_pv'
  AND e.scope = 'build'
ORDER BY t.deadline, t.id
LIMIT 15;

-- 6. Presupuesto por moneda original. Nunca se suman monedas distintas: 1 CZK no vale 1 EUR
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

-- 7. Las 10 licitaciones abiertas de mayor importe, ya en euros
SELECT
    t.id,
    substr(COALESCE(NULLIF(e.title_es, ''), t.title), 1, 60)  AS titulo,
    t.country                                                 AS pais,
    e.technology                                              AS tecnologia,
    CAST(ROUND(t.budget_eur) AS INTEGER)                      AS mayor_importe_eur
FROM tenders t
LEFT JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'))
  AND t.budget_eur IS NOT NULL
ORDER BY t.budget_eur DESC, t.id
LIMIT 10;

-- 8. La licitacion abierta de mayor importe de cada tecnologia (funcion de ventana)
WITH ranking AS (
    SELECT
        e.technology,
        t.country,
        t.budget_eur,
        COALESCE(NULLIF(e.title_es, ''), t.title)  AS titulo,
        ROW_NUMBER() OVER (
            PARTITION BY e.technology
            ORDER BY t.budget_eur DESC, t.id
        ) AS puesto
    FROM tenders t
    JOIN extractions e
      ON e.tender_id = t.id
     AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
    WHERE t.form_type = 'competition'
      AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'))
      AND t.budget_eur IS NOT NULL
)
SELECT
    technology                            AS tecnologia,
    country                               AS pais,
    CAST(ROUND(budget_eur) AS INTEGER)    AS importe_eur,
    substr(titulo, 1, 60)                 AS titulo
FROM ranking
WHERE puesto = 1
ORDER BY importe_eur DESC, tecnologia;

-- 9. Urgencia de los plazos de las licitaciones, en tramos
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
WHERE form_type = 'competition'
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

-- 11. Importe en euros por tecnologia, entre las licitaciones abiertas
SELECT
    e.technology                                  AS tecnologia,
    COUNT(*)                                      AS licitaciones,
    COUNT(t.budget_eur)                           AS con_importe,
    CAST(ROUND(SUM(t.budget_eur)) AS INTEGER)     AS total_eur,
    CAST(ROUND(AVG(t.budget_eur)) AS INTEGER)     AS media_eur
FROM tenders t
JOIN extractions e
  ON e.tender_id = t.id
 AND e.prompt_version = (SELECT MAX(prompt_version) FROM extractions)
WHERE t.form_type = 'competition'
  AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= date('now'))
GROUP BY e.technology
ORDER BY total_eur DESC, tecnologia;

-- 12. Licitaciones publicadas por mes
SELECT
    substr(publication_date, 1, 7)  AS mes,
    COUNT(*)                        AS licitaciones
FROM tenders
GROUP BY mes
ORDER BY mes;

-- 13. Extracciones por modelo y version de prompt
SELECT
    model                             AS modelo,
    prompt_version                    AS version_prompt,
    COUNT(*)                          AS extracciones,
    substr(MIN(extracted_at), 1, 10)  AS primera,
    substr(MAX(extracted_at), 1, 10)  AS ultima
FROM extractions
GROUP BY model, prompt_version
ORDER BY ultima DESC;

-- 14. Historial de ejecuciones del pipeline
SELECT
    id,
    substr(started_at, 1, 16)        AS inicio_utc,
    status                           AS estado,
    raw_count                        AS descargadas,
    ai_count                         AS extraidas,
    ROUND(elapsed_secs / 60.0, 1)    AS minutos
FROM pipeline_runs
ORDER BY started_at;
