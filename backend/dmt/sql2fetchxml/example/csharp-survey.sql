/* The answers to the course surveys of the last 30 days, one row per answer, with what each learner
   answered as columns. The kind of script a report ran on the SQL Server of the database: the
   statement put together as text in variables and run by EXEC, the labels of a choice joined from
   StringMap, the report's pre-filter given as a query. */
declare @CRM_Filteredcr_survey nvarchar(max) = 'select cr_survey.* from cr_survey with (nolock)'
declare @sqlPivot nvarchar(max) = ''
declare @sqlSelect nvarchar(max) = ''
declare @sqlFrom nvarchar(max) = ''
declare @sqlWhere nvarchar(max) = ''

/* the answers of a survey, one row per question, turned into one column per question */
set @sqlPivot = N'
with answer as (
  select q.cr_surveyresponseid,
    max(q.q1) as q1,
    max(q.q2) as q2,
    max(q.q3) as q3,
    max(q.q4) as q4
  from (
    select cr_surveyresponseid,
      case when cr_questionno = 1 then cr_answer end as q1,
      case when cr_questionno = 2 then cr_answer end as q2,
      case when cr_questionno = 3 then cr_answer end as q3,
      case when cr_questionno = 4 then cr_answer end as q4
    from cr_surveyanswer with (nolock)   --one row per question
    where statecode = 0
  ) q
  group by q.cr_surveyresponseid
)
'

set @sqlSelect = N'
select
  r.cr_surveyresponseid,                  --response id
  s.cr_name as survey,                    --survey
  replace(convert(varchar(10), dateadd(hour, 9, r.createdon), 120), ''-'', ''/'') as answeredon,   --answered on
  r.cr_learnername as learner,            --learner
  case when r.cr_rating >= 4 then ''good''
       when r.cr_rating >= 2 then ''fair''
       when r.cr_rating is null then ''none''
       else ''poor'' end as rating,       --rating
  case when (r.cr_city is not null and r.cr_city <> '''')
         or (r.cr_country is not null and r.cr_country <> '''')
       then isnull(r.cr_city, '''') + case when r.cr_country is not null then '' ('' + r.cr_country + '')'' else '''' end
  end as place,                           --where from
  channel.Value as channel,               --how they heard of it
  c.cr_name as course,                    --course
  a.q1,                                   --answer 1
  a.q2,                                   --answer 2
  a.q3,                                   --answer 3
  a.q4                                    --answer 4
'

set @sqlFrom = N'
from cr_surveyresponse r with (nolock)                       --responses
inner join (' + @CRM_Filteredcr_survey + N') s               --surveys, as the report filtered them
  on r.cr_surveyid = s.cr_surveyid
  and s.statuscode = 1
left join answer a on a.cr_surveyresponseid = r.cr_surveyresponseid
left join cr_course c with (nolock) on c.cr_courseid = r.cr_courseid
left join EntityView ev with (nolock) on ev.Name = ''cr_surveyresponse''
left join StringMap channel                                  --labels of the channel
  on r.cr_channel = channel.AttributeValue
  and channel.AttributeName = ''cr_channel''
  and ev.ObjectTypeCode = channel.ObjectTypeCode
'

set @sqlWhere = N'
where r.statuscode = 1
  and s.cr_surveytype = 100000001
  and convert(varchar(10), dateadd(hour, 9, r.modifiedon), 120) >= convert(varchar(10), dateadd(dd, -30, getdate()), 120)
'

exec(@sqlPivot + @sqlSelect + @sqlFrom + @sqlWhere)
