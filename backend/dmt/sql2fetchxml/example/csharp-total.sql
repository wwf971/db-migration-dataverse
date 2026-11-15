/* The courses whose seats are nearly all taken: a batch with variables, as a nightly job ran it. */
declare @days int = 60
declare @since datetime = dateadd(day, -@days, getdate())
declare @least int = 5

select top 20
  c.cr_name as course,                         --course
  t.fullname as trainer,                       --trainer
  count(*) as taken,                           --seats taken
  c.cr_capacity as capacity,                   --capacity
  sum(e.cr_fee) as income,                     --income
  max(e.createdon) as lastenrolled             --last enrolled
from cr_course c
join cr_enrollment e on e.cr_courseid = c.cr_courseid
join systemuser t on t.systemuserid = c.cr_trainerid
where c.statecode = 0
  and e.statecode = 0
  and e.createdon >= @since
group by c.cr_name, t.fullname, c.cr_capacity
having count(*) >= @least
order by count(*) desc, c.cr_name
