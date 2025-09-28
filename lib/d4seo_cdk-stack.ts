import * as cdk from "aws-cdk-lib";
import { Construct } from "constructs";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as secrets from "aws-cdk-lib/aws-secretsmanager";
import * as path from "path";
import { Asset } from "aws-cdk-lib/aws-s3-assets";
import { OpenApiGatewayToLambda } from "@aws-solutions-constructs/aws-openapigateway-lambda";
import { PythonFunction } from "@aws-cdk/aws-lambda-python-alpha";

export class D4SeoCdkStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // ---- Lambda (Python) ----
    const fn = new PythonFunction(this, "Data4SeoProxyFn", {
      runtime: lambda.Runtime.PYTHON_3_13,
      handler: "handler",
      entry: "./lambda/",
      timeout: cdk.Duration.seconds(20),
      memorySize: 512,
      environment: {
        DATAFORSEO_BASE: "https://sandbox.dataforseo.com", // prod: https://api.dataforseo.com
      },
    });

    // ---- OpenAPI as S3 Asset ----
    const apiDefinitionAsset = new Asset(this, "ApiDefinitionAsset", {
      path: path.join(__dirname, "../openapi/openapi.yaml"),
    });

    // ---- Solutions Construct: OpenAPI -> API Gateway + integrate Lambda by placeholder ID ----
    const apiPattern = new OpenApiGatewayToLambda(this, "OpenApiToLambda", {
      apiDefinitionAsset,
      apiIntegrations: [
        {
          id: "SearchVolumeHandler",
          existingLambdaObj: fn, // map placeholder to this function
        },
      ],
      // Optional: override API GW defaults (edge-optimized, logging, tracing) – see docs
      // apiGatewayProps: { restApiName: 'DfSeoProxy' },
    });

    new cdk.CfnOutput(this, "ApiUrl", {
      value: apiPattern.apiGateway.url ?? "",
    });
  }
}
