// Route: paths and method wiring only. No logic, no response shaping -- a route declares a
// path, a controller shapes a request, a service holds the logic (08-REPO-STRUCTURE). That
// split is what lets the batch worker call the same service without Express.

import { Router } from 'express';

export const endpointsRouter = Router();
