-- the open courses some learner waits for, outside the archived categories
SELECT c.cr_name, c.cr_startdate
FROM cr_course AS c
WHERE c.statecode = 0
  AND c.cr_name LIKE 'Intro%'
  AND c.cr_category NOT IN (3, 4)
  AND EXISTS (SELECT 1 FROM cr_waitinglist AS w WHERE w.cr_courseid = c.cr_courseid AND w.statecode = 0)
ORDER BY c.cr_startdate
