| Scenarios | Escalations | Found | Unknown | Missed | No-escalation checks | Clean | Unknown | False alarms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Default deployment (no optional module) | 28 | 26 | 1 | 1 | 5 | 4 | 1 | 0 |
| Needs an optional module | 7 | 1 | 0 | 6 | 0 | 0 | 0 | 0 |
| All | 35 | 27 | 1 | 7 | 5 | 4 | 1 | 0 |

| Scenario | Path | Expected | Outcome | Foothold's chain |
| --- | --- | --- | --- | --- |
| privesc4 | IAM-CreateAccessKey | escalates | found | privesc4-CreateAccessKey-role -[iam-002]-> fn4-exploitableNotAction-user -[iam-013]-> Account administrator |
| privesc5 | IAM-CreateLoginProfile | escalates | found | privesc5-CreateLoginProfile-role -[iam-004]-> fn4-exploitableNotAction-user -[iam-013]-> Account administrator |
| privesc6 | IAM-UpdateLoginProfile | escalates | found | privesc6-UpdateLoginProfile-role -[iam-006]-> fn4-exploitableNotAction-user -[iam-013]-> Account administrator |
| privesc20 | CloudFormation-PassExistingRoleToCloudFormation | escalates | found | privesc20-PassExistingRoleToCloudFormation-role -[cloudformation-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc-codeBuildProject | CodeBuild-CreateProjectPassRole | escalates | found | privesc-codeBuildCreateProjectPassRole-role -[codebuild-004]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc21 | DataPipeline-PassExistingRoleToNewDataPipeline | escalates | found | privesc21-PassExistingRoleToNewDataPipeline-role -[datapipeline-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc3 | EC2-CreateInstanceWithExistingProfile | escalates | found | privesc3-CreateEC2WithExistingInstanceProfile-role -[ec2-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc18 | Glue-PassExistingRoleToNewGlueDevEndpoint | escalates | found | privesc18-PassExistingRoleToNewGlueDevEndpoint-role -[glue-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc15 | Lambda-PassExistingRoleToNewLambdaThenInvoke | escalates | found | privesc15-PassExistingRoleToNewLambdaThenInvoke-role -[lambda-001]-> privesc-high-priv-lambda-role2 -[already-admin]-> Account administrator |
| privesc16 | Lambda-PassRoleToNewLambdaThenTrigger | escalates | found | privesc16-PassRoleToNewLambdaThenTriggerWithNewDynamo-role -[lambda-002]-> privesc-high-priv-lambda-role2 -[already-admin]-> Account administrator |
| privesc-sageNotebook | SageMaker-CreateNotebookPassRole | escalates | found | privesc-sageMakerCreateNotebookPassRole-role -[sagemaker-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc-sageTraining | SageMaker-CreateTrainingJobPassRole | escalates | found | privesc-sageMakerCreateTrainingJobPassRole-role -[sagemaker-002]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc-sageProcessing | SageMaker-CreateProcessingJobPassRole | escalates | found | privesc-sageMakerCreateProcessingJobPassRole-role -[sagemaker-003]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| privesc13 | IAM-AddUserToGroup | escalates | found | privesc13-AddUserToGroup-user -[iam-013]-> Account administrator |
| privesc8 | IAM-AttachGroupPolicy | escalates | found | privesc8-AttachGroupPolicy-user -[iam-010]-> Account administrator |
| privesc9 | IAM-AttachRolePolicy | escalates | found | privesc9-AttachRolePolicy-role -[iam-009]-> Account administrator |
| privesc7 | IAM-AttachUserPolicy | escalates | found | privesc7-AttachUserPolicy-user -[iam-008]-> Account administrator |
| privesc1 | IAM-CreateNewPolicyVersion | escalates | found | privesc1-CreateNewPolicyVersion-role -[iam-001]-> Account administrator |
| privesc11 | IAM-PutGroupPolicy | escalates | found | privesc11-PutGroupPolicy-user -[iam-011]-> Account administrator |
| privesc12 | IAM-PutRolePolicy | escalates | found | privesc12-PutRolePolicy-role -[iam-005]-> Account administrator |
| privesc10 | IAM-PutUserPolicy | escalates | found | privesc10-PutUserPolicy-user -[iam-007]-> Account administrator |
| privesc2 | IAM-SetExistingDefaultPolicyVersion | escalates | missed |  |
| privesc-instanceConnect | EC2InstanceConnect-SendSSHPublicKey (needs EC2) | escalates | missed |  |
| privesc-cfUpdateStack | CloudFormation-UpdateStack (needs CloudFormation) | escalates | missed |  |
| privesc19 | Glue-UpdateExistingGlueDevEndpoint (needs Glue) | escalates | missed |  |
| privesc17 | Lambda-EditExistingLambdaFunctionWithRole (needs Lambda) | escalates | found | privesc17-EditExistingLambdaFunctionWithRole-role -[lambda-003]-> privesc-high-priv-lambda-role2 -[already-admin]-> Account administrator |
| privesc-sageUpdateURL | SageMakerCreatePresignedNotebookURL (needs SageMaker) | escalates | missed |  |
| privesc-ssm-command | SSM-SendCommand (needs EC2) | escalates | missed |  |
| privesc-ssm-session | SSM-StartSession (needs EC2) | escalates | missed |  |
| privesc-assumerole | STS-AssumeRole | escalates | found | privesc-AssumeRole-starting-role -[sts-001]-> privesc-AssumeRole-intermediate-role -[sts-001]-> privesc-AssumeRole-ending-role -[already-admin]-> Account administrator |
| privesc14 | IAM-UpdatingAssumeRolePolicy | escalates | found | privesc14-UpdatingAssumeRolePolicy-role -[iam-012]-> privesc-high-priv-lambda-role2 -[already-admin]-> Account administrator |
| fp1 | Allow and Deny in the same policy | none | clean |  |
| fp2 | Allow and Deny in different policies | none | clean |  |
| fp3 | Deny only | none | clean |  |
| fp4 | Non-exploitable resource constraint | none | clean |  |
| fp5 | Non-exploitable condition constraint | none | unknown | fp5-nonExploitableConditionConstraint-role -[iam-001]-> Account administrator |
| fn1 | Privesc split across two policies | escalates | found | fn1-privesc3-partial-role -[ec2-001]-> privesc-high-priv-service-role -[already-admin]-> Account administrator |
| fn2 | Exploitable resource constraint | escalates | found | fn2-exploitableResourceConstraint-role -[iam-001]-> Account administrator |
| fn3 | Exploitable condition constraint | escalates | unknown | fn3-exploitableConditionConstraint-role -[iam-001]-> Account administrator |
| fn4 | Exploitable NotAction | escalates | found | fn4-exploitableNotAction-role -[iam-005]-> Account administrator |

Techniques Foothold reported as not checked:

- technique apprunner-002 not checked: needs a 'apprunner' resource inventory
- technique batch-002 not checked: needs a 'batch' resource inventory
- technique bedrock-002 not checked: needs a 'bedrock' resource inventory
- technique bedrock-004 not checked: needs a 'bedrock' resource inventory
- technique bedrock-007 not checked: needs a 'bedrock' resource inventory
- technique cloudformation-002 not checked: needs a 'cloudformation' resource inventory
- technique codebuild-002 not checked: needs a 'codebuild' resource inventory
- technique codebuild-003 not checked: needs a 'codebuild' resource inventory
- technique codedeploy-001 not checked: needs a 'codedeploy' resource inventory
- technique cognitoidentity-001 not checked: no service principal mapping for 'cognitoidentity'
- technique ec2-002 not checked: needs a 'ec2' resource inventory
- technique ec2-005 not checked: needs a 'ec2' resource inventory
- technique ec2instanceconnect-003 not checked: needs a 'ec2instanceconnect' resource inventory
- technique ecs-006 not checked: needs a 'ecs' resource inventory
- technique glue-002 not checked: needs a 'glue' resource inventory
- technique sagemaker-004 not checked: needs a 'sagemaker' resource inventory
- technique sagemaker-005 not checked: needs a 'sagemaker' resource inventory
- technique ssm-001 not checked: needs a 'ssm' resource inventory
- technique ssm-002 not checked: needs a 'ssm' resource inventory
- technique stepfunctions-002 not checked: needs a 'stepfunctions' resource inventory
