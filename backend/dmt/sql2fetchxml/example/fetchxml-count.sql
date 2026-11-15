-- how many enrollments each course had, month by month
SELECT e.cr_courseid, MONTH(e.cr_enrolledon) AS month, COUNT(*) AS enrollments
FROM cr_enrollment AS e
WHERE e.statecode = 0
  AND e.cr_enrolledon = thisyear()
GROUP BY e.cr_courseid, MONTH(e.cr_enrolledon)
ORDER BY e.cr_courseid, month
