/* The enrollments made this week, with the course and the learner: the kind of statement a report
   ran on the SQL Server of the database. */
select
  e.cr_enrollmentid,                                              --enrollment id
  c.cr_name as course,                                            --course
  e.cr_learnername as learner,                                    --learner
  e.cr_statusname as status,                                      --status
  convert(varchar(10), dateadd(hour, 9, e.createdon), 111) as enrolledon,   --enrolled on (Japan)
  case when e.cr_fee is null then 'free'
       when e.cr_fee >= 50000 then 'premium'
       else 'standard' end as plan,                               --plan
  upper(left(c.cr_code, 3)) + '-' + e.cr_seatno as seat           --seat
from cr_enrollment e with (nolock)                                --enrollments
inner join cr_course c with (nolock)                              --courses
  on c.cr_courseid = e.cr_courseid
  and c.statecode = 0
where e.statecode = 0
  and e.createdon >= dateadd(day, -7, getdate())
order by e.createdon desc
