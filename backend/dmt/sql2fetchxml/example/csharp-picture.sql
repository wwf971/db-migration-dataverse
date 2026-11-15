/* The courses someone is enrolled in, each with the file name its latest picture is exported under.
   A plain statement, as an export job ran it on the SQL Server of the database: the latest picture
   is the note with no later picture of the same course (NOT EXISTS), the courses are those an
   enrollment names (IN), and the file name is put together from the code of the course, the day and
   the time the picture was added, and the ending of its own file name. */
select
  c.cr_code,                                        --code
  c.cr_name,                                        --course
  case when n.annotationid is not null
       then c.cr_code + '_' + convert(varchar(8), dateadd(hh, 9, n.createdon), 112)
            + replace(convert(varchar(8), dateadd(hh, 9, n.createdon), 114), ':', '')
            + right(n.filename, charindex('.', reverse(n.filename)))
       else ''
  end as picture                                    --picture
from cr_course c
left join annotation n                              --notes of the course
  on c.cr_courseid = n.objectid
  and not exists (
    select n2.createdon from annotation n2
    where n2.objectid = n.objectid
      and n2.createdon > n.createdon
      and n2.documentbody is not null
      and left(n2.mimetype, 5) = 'image'
  )
  and n.documentbody is not null
  and left(n.mimetype, 5) = 'image'
where c.cr_courseid in (select e.cr_courseid from cr_enrollment e where e.statecode = 0)
order by c.cr_code
