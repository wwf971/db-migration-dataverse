SELECT TOP 50 a.name, a.revenue, c.fullname
FROM account AS a
LEFT JOIN contact AS c ON c.contactid = a.primarycontactid
WHERE a.statecode = 0
  AND a.createdon = lastxdays(30)
ORDER BY a.revenue DESC
