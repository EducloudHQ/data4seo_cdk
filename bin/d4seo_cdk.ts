#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { D4SeoCdkStack } from "../lib/d4seo_cdk-stack";

const app = new cdk.App();
new D4SeoCdkStack(app, "Data4SeoCdkStack", {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION,
  },
});
