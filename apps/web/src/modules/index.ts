import {categoryPage} from './category'
import {solutionPage} from './solution'
import {propertyPage} from './property'
import {legalPage} from './legal'
import {locationPage} from './location'
import type {ModuleNav, ModuleSpec} from './types'

export type {ModuleNav, ModuleSpec} from './types'
export const MODULE_INFO:Record<ModuleNav,ModuleSpec> = {
  Category: categoryPage,
  Solution: solutionPage,
  Property: propertyPage,
  Location: locationPage,
  Legal: legalPage,
}
export const MODULE_NAV:ModuleNav[] = ['Category', 'Solution', 'Property', 'Location', 'Legal']
export function isModuleNav(value:string):value is ModuleNav {
  return MODULE_NAV.includes(value as ModuleNav)
}
export function moduleOfCategory(category:string):ModuleNav {
  if(category === 'Property')return 'Property'
  if(category === 'Location')return 'Location'
  if(category === 'Legal')return 'Legal'
  if(category === 'Solution' || category === 'Sub-solution')return 'Solution'
  return 'Category'
}
