/* The responses to the course surveys changed in the last 15 days, one row per response, with the
   question and the answer of each numbered question as columns. A feedback form numbers no question:
   of it, the first two questions are taken in the order they were asked, numbered by ROW_NUMBER and
   turned into columns by PIVOT. The kind of script a report ran on the SQL Server of the database:
   one join per number of a question, and a pre-filter that joins the surveys it keeps. */
declare @CRM_Filteredcr_surveyresponse nvarchar(max) = 'select cr_surveyresponse.* from cr_surveyresponse with (nolock) inner join cr_survey with (nolock) on cr_surveyresponse.cr_surveyid = cr_survey.cr_surveyid and cr_survey.statuscode = 1 and cr_survey.cr_surveytype in (''100000000'',''100000001'')'
declare @sqlWith nvarchar(max) = ''
declare @sqlSelect nvarchar(max) = ''
declare @sqlFrom nvarchar(max) = ''

/* the questions of a feedback form, in the order they were asked: the first two as columns */
set @sqlWith = N'
with asked as (
  select cr_surveyresponseid, [1] question1, [2] question2
  from (
    select r.cr_surveyresponseid,
      row_number() over (partition by r.cr_surveyresponseid order by q.createdon asc) as pos,
      q.cr_question question                            --the question asked
    from (' + @CRM_Filteredcr_surveyresponse + N') r    --responses
    left join cr_surveyanswer q with (nolock)           --what was asked and answered
      on r.cr_surveyresponseid = q.cr_surveyresponseid
      and q.statecode = 0
    where r.statuscode = 1
      and r.cr_form not in (''100000000'')
  ) numbered
  pivot (max(question) for pos in ([1], [2])) turned
)
'

set @sqlSelect = N'
select
  r.cr_surveyresponseid,                                                        --response id
  format(dateadd(hour, 9, r.createdon), ''yyyy/MM/dd HH:mm'') as answeredon,    --answered on
  count(*) over (partition by r.cr_surveyid) as responses,                      --responses to its survey
  case when r.cr_form in (''100000000'') then cast(a1.cr_questionno as nvarchar)
       else ''''
  end as no1,                                                                   --number 1
  case when r.cr_form in (''100000000'') then a1.cr_question
       else asked.question1
  end as question1,                                                             --question 1
  a1.cr_answer as answer1,                                                      --answer 1
  case when r.cr_form in (''100000000'') then cast(a2.cr_questionno as nvarchar)
       else ''''
  end as no2,                                                                   --number 2
  case when r.cr_form in (''100000000'') then a2.cr_question
       else asked.question2
  end as question2,                                                             --question 2
  a2.cr_answer as answer2,                                                      --answer 2
  a3.cr_questionno as no3,                                                      --number 3
  a3.cr_question question3,                                                     --question 3
  a3.cr_answer answer3                                                          --answer 3
'

set @sqlFrom = N'
from (' + @CRM_Filteredcr_surveyresponse + N') r                 --responses, as the report filtered them
left join cr_surveyanswer a1 with (nolock)                       --answer to question 1
  on r.cr_surveyresponseid = a1.cr_surveyresponseid
  and a1.cr_questionno = 1
  and a1.statecode = 0
left join cr_surveyanswer a2 with (nolock)                       --answer to question 2
  on r.cr_surveyresponseid = a2.cr_surveyresponseid
  and a2.cr_questionno = 2
  and a2.statecode = 0
left join cr_surveyanswer a3 with (nolock)                       --answer to question 3
  on r.cr_surveyresponseid = a3.cr_surveyresponseid
  and a3.cr_questionno = 3
  and a3.statecode = 0
left join asked                                                  --the questions of a feedback form
  on r.cr_surveyresponseid = asked.cr_surveyresponseid
where convert(varchar(10), dateadd(hour, 9, r.modifiedon), 120) >= convert(varchar(10), dateadd(dd, -15, getdate()), 120)
'

exec(@sqlWith + @sqlSelect + @sqlFrom)
