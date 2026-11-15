/* The enrollments of a period, one row per topic of the course enrolled in. The kind of script a
   report screen ran on the SQL Server of the database: the period is given by the screen (@from,
   @to: either may be left empty), and each is a test added to the text only when it is given; the
   topics of a course are one text ("sql;data"), split into rows; the label of the level is joined
   from StringMap to a column of the common table expression. */
declare @from datetime = '2026-10-01'      --enrolled from
declare @to datetime                       --enrolled to: not given
declare @fromText nvarchar(30) = case when @from is not null then convert(varchar(10), @from, 120) + ' 00:00:00' end
declare @toText nvarchar(30) = case when @to is not null then convert(varchar(10), @to, 120) + ' 23:59:59' end
declare @sql nvarchar(max) = ''

set @sql = N'
with enrolled as (
  select e.cr_enrollmentid, e.cr_learnername as learner, e.cr_level, given.cr_name as course, given.trainer, given.cr_topics
  from cr_enrollment e                                   --enrollments
  left join (select c.*, u.fullname as trainer from cr_course c
             inner join systemuser u on u.systemuserid = c.cr_trainerid) given   --courses, with who gives them
    on given.cr_courseid = e.cr_courseid
  where e.statecode = 0 and 1=1
'

if @fromText <> ''
  set @sql = @sql + 'and dateadd(hour, 9, e.createdon) >= ''' + @fromText + ''' and 1=1'
if @toText <> ''
  set @sql = @sql + 'and dateadd(hour, 9, e.createdon) <= ''' + @toText + ''' and 1=1'

set @sql = @sql + N'
)
select
  x.learner,                  --learner
  x.course,                   --course
  x.trainer,                  --trainer
  level.Value as level,       --level
  t.value as topic            --topic
from enrolled x
cross apply string_split(x.cr_topics, '';'') t           --one row per topic
left join EntityView ev on ev.Name = ''cr_enrollment''
left join StringMap level                                --labels of the level
  on x.cr_level = level.AttributeValue
  and level.AttributeName = ''cr_level''
  and ev.ObjectTypeCode = level.ObjectTypeCode
order by x.learner, t.value
'

exec(@sql)
